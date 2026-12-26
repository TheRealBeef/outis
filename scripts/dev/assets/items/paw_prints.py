#!/usr/bin/env python3
""""paw prints" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets). A flat ground decal like footprints: a left and a right animal paw print
(a main pad and four toe pads) pressed into mud, lying on the ground seen from a scene's raised side angle
(walking right, the depth squashed by the same SIDE_K as footprints), the right print a stride ahead and
nearer. No motion, no ground shadow (a mark on the ground): a scene lays it on its ground line (a trail
across snow, a muddy path).

- ``SKELETON``: body (root: the left / rear print) + print_r (the right / leading print), the same in every style;
- ``PROPS``: per style the pad / toe sizes and the stride offset;
- ``draw_<style>(r, P, T, pid)``: that style's own construction, the prints laid out top-down (world coords,
  toes forward) and mapped by the view transform ``T`` (one view: side, the ground decal);
- ``build(style)``: skeleton + drawing + metadata + colour variants (brown mud / grey dust).

    python scripts/dev/assets/items/paw_prints.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/paw_prints.py --style simple --save

Each pad is a hollow: rounded = chunky soft pads, toes set well apart (the thick ink closes narrow gaps), flat;
simple = faceted cut-card pads and toes, one straight-chord shade wall on the main pad; professional = a
real-ratio three-lobed main pad and oval toes, a shade wall and a lit floor.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="paw_prints", name="paw prints", emoji="1F43E", group="animals_nature", subgroup="animal-mammal",
            tags=["paw prints", "paw print", "pawprints", "tracks", "animal tracks", "dog", "cat", "pet", "trail",
                  "ground decal", "mud", "snow"],
            kind="prop", template="object_rigid", drawn="side", main="print", tier=2,
            aliases=["paw print", "pawprints", "animal tracks", "dog tracks", "cat tracks"])

SKELETON = {"body": (None, 0, "body"), "print_r": ("body", 1, None)}
SIDE_K = 0.6
PAW_CM = 7.0

PROPS = {
    "rounded": {"pad": (31, 46), "dx": 58, "ahead": 72,
                "toes": [(-19, -77, 9, 12.5, -8), (19, -77, 9, 12.5, 8), (-45, -54, 8.5, 11.5, -34),
                         (45, -54, 8.5, 11.5, 34)]},
    "simple": {"pad": (29, 44), "dx": 52, "ahead": 66, "chord": (0.7, 0.1),
               "toes": [(-16, -72, 8.5, 12, -8), (16, -72, 8.5, 12, 8), (-39, -51, 8, 11, -32),
                        (39, -51, 8, 11, 32)]},
    "professional": {"pad": (28, 42), "dx": 50, "ahead": 64, "floor": 0.8,
                     "toes": [(-14.5, -68, 7.8, 11, -8), (14.5, -68, 7.8, 11, 8), (-35, -49, 7.2, 10, -32),
                              (35, -49, 7.2, 10, 32)]},
}


def part(r, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [0, 0], parent=parent, std=std, z=z)


def ell(cx, cy, rx, ry, n=20, tilt=0.0, start=0.0):
    c, s = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    out = []
    for i in range(n):
        a = start + 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * c - y * s, cy + x * s + y * c))
    return out


def pad_outline(hw, ln, lobes=True):
    """The main (metacarpal) pad: a domed front, broad shoulders, a three-lobed back edge (lobes=False: one soft
    curve), control points for spline / soft."""
    pts = [(0, -ln), (hw * 0.55, -ln * 0.95), (hw * 0.9, -ln * 0.74), (hw, -ln * 0.45), (hw * 0.88, -ln * 0.15),
           (hw * 0.66, -ln * 0.01)]
    if lobes:
        pts += [(hw * 0.5, -ln * 0.03), (hw * 0.34, -ln * 0.15), (hw * 0.18, -ln * 0.03), (0, 0.0)]
    else:
        pts += [(hw * 0.3, 0.0), (0, 0.0)]
    left = [(-x, y) for x, y in reversed(pts[1:-1])]
    return pts + left


class Prints:
    """The two prints in top-down world coords (X right, Y up = forward negative) and the side view transform,
    grounded (lowest point on y 0, box centred on x 0)."""

    def __init__(self, P):
        self.P = P
        hw, ln = P["pad"]
        self.mid = -(ln + max(-t[1] + t[3] for t in P["toes"])) / 4
        self.place = {"body": (-P["dx"], 0.0, -1), "print_r": (P["dx"], -P["ahead"], 1)}
        allpts = []
        for pid in self.place:
            allpts += self.world(pid, pad_outline(hw, ln)) + [q for t in self.toes() for q in self.world(pid, t)]
        pts = [self._raw(p) for p in allpts]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.off = (-(min(xs) + max(xs)) / 2, -max(ys))

    def length(self):
        """Base print length (back of the pad to the middle toes' tips)."""
        return max(-t[1] + t[3] for t in self.P["toes"])

    def toes(self, n=20):
        return [ell(cx, cy, rx, ry, n, tilt) for cx, cy, rx, ry, tilt in self.P["toes"]]

    def world(self, pid, pts):
        """Base right-paw points -> world: the left paw mirrors, centred on its place."""
        X, Y, side = self.place[pid]
        return [(X + (x if side > 0 else -x), Y + y - self.mid) for x, y in pts]

    @staticmethod
    def _raw(p):
        x, y = p
        return (-y, x * SIDE_K)

    def __call__(self, pid, pts):
        dx, dy = self.off
        return [(round(x + dx, 2), round(y + dy, 2)) for x, y in (self._raw(p) for p in self.world(pid, pts))]


def _box(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _shift(pts, cx, cy, k, ox, oy):
    return [(cx + (x - cx) * k + ox, cy + (y - cy) * k + oy) for x, y in pts]


# ── rounded: chunky soft pads (one soft hull each, no lobes: the thick ink would pinch them), fat oval toes
# set well apart; flat brown, no inner shading (only big round objects shade), no gloss ──

def draw_rounded(r, P, T, pid):
    hw, ln = P["pad"]
    r.poly(even(T(pid, soft(pad_outline(hw, ln, lobes=False), 9, 40)), 3), "$print", smooth=True)
    for toe in T.toes(24):
        r.poly(T(pid, toe), "$print", smooth=True)


def draw_simple(r, P, T, pid):
    hw, ln = P["pad"]
    base = [(0, -ln), (hw * 0.62, -ln * 0.9), (hw, -ln * 0.5), (hw * 0.86, -ln * 0.08), (hw * 0.4, 0),
            (-hw * 0.4, 0), (-hw * 0.86, -ln * 0.08), (-hw, -ln * 0.5), (-hw * 0.62, -ln * 0.9)]
    pad = T(pid, fillet(base, 2.4, 2))
    r.poly(pad, "$print")
    x0, y0, x1, y1 = _box(pad)
    h = y1 - y0
    wall, _floor = shade_split(pad, (x0 - 2, y0 + h * P["chord"][0]), (x1 + 2, y0 + h * P["chord"][1]), least=6)
    if wall:
        r.poly(wall, "$print.shade", stroke="none")
    for cx, cy, rx, ry, tilt in P["toes"]:
        toe = ell(cx, cy, rx, ry, 7, tilt, start=-math.pi / 2)
        r.poly(T(pid, fillet(toe, 1.2, 2)), "$print")


def draw_professional(r, P, T, pid):
    hw, ln = P["pad"]
    pad = T(pid, spline(pad_outline(hw, ln), per=5))
    r.poly(pad, "$print")
    x0, y0, x1, y1 = _box(pad)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = x1 - x0, y1 - y0
    k = P["floor"]
    r.poly(_shift(pad, cx, cy, 0.96, 0.3, 0.3), "$print.shade", stroke="none")
    flat = [(x * k, -ln * 0.5 + (y + ln * 0.5) * k - ln * 0.06) for x, y in spline(pad_outline(hw, ln, False), per=5)]
    floor = T(pid, flat)
    r.poly(_shift(floor, cx, cy, 1, w * (1 - k) * 0.12, h * (1 - k) * 0.17), "$print.light", stroke="none")
    r.poly(floor, "$print", stroke="none")
    for t in T.toes(18):
        r.poly(T(pid, t), "$print")


COLOURS = {
    "rounded": {"print": "#b0662e", "line": "#4a2a12"},
    "simple": {"print": "#c07a40", "line": "#74491f"},
    "professional": {"print": "#975f3c", "line": "#3d2618"},
}
PRINT = {
    "brown": {s: (c["print"], c["line"]) for s, c in COLOURS.items()},
    "grey": {"rounded": ("#8f969e", "#2f3338"), "simple": ("#9aa3ad", "#565d66"),
             "professional": ("#8c9096", "#37393c")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft pads with fat round toes set apart, flat",
        "simple": "faceted cut-card pads and toes with a straight-chord shade wall",
        "professional": "a three-lobed main pad and oval toes at real ratios, a shade wall and a lit floor"}


def _make(style):
    P = PROPS[style]
    T = Prints(P)
    r = Rig("Paw prints", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    for pid in SKELETON:
        part(r, pid)
        DRAW[style](r, P, T, pid)
    return r


def _size():
    """size_cm from the middle style (simple): the print's real length PAW_CM sets the scale; h / w = the drawn box,
    d = the real spread across the track (the squashed depth)."""
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = PAW_CM / Prints(PROPS["simple"]).length()
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": round((y1 - y0) / SIDE_K * k, 1)}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), shadow="none", **META)
    r.view("side", {})
    for name, cols in PRINT.items():
        fill, ink = cols[style]
        r.variant("colour", name, colours={"print": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} paw prints: a left and a right animal paw print (a main pad and "
                             f"four toes) pressed into mud, the right one a stride ahead and nearer ({LOOK[style]}), "
                             f"lying flat on the ground seen from the scene's raised side angle (walking right): a "
                             f"ground decal; place it on the ground line (a trail: several in a row), no shadow, no "
                             f"motion. Parts: body (left print), print_r (right print). Colours brown / grey.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "paw_prints"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"paw_prints-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
