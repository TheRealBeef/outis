#!/usr/bin/env python3
"""A tuft of grass in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making
assets prompt): SKELETON, PROPS per style, one shared blade layout (BLADES), draw_<style>(r, J, P),
build(style). Cutout scenery draws dozens of these per scene, so it stays light (10 parts, about a dozen
shapes); each blade is a short stem chain (stem_1 .. stem_3) the sway clip bends, a little lag per blade for
a ripple. No own ground ellipse: plants cast the style's shadow.

    python scripts/dev/assets/items/grass.py                        # every style: check sheets
    python scripts/dev/assets/items/grass.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the tuft. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="grass", name="grass", group="animals_nature", subgroup="plant-other",
            tags=["grass", "lawn", "meadow", "plant", "nature"], kind="plant", template="plant",
            size_cm=14, drawn="side", main="leaf", tier=1, aliases=["grass tuft", "tuft of grass", "tuft"])

BLADES = [
    (-5, 0.70, -0.42, True, 2, 0.0),
    (4, 0.82, 0.36, True, 2, 0.14),
    (-1, 1.00, -0.10, False, 3, 0.07),
    (5, 0.58, 0.50, False, 2, 0.21),
]

PROPS = {
    "rounded": {"H": 112, "w0": 8.5, "w1": 3.4, "spread": 2.0},
    "simple": {"H": 116, "w0": 7.5, "w1": 0.0, "spread": 1.8},
    "professional": {"H": 124, "w0": 5.0, "w1": 0.0, "spread": 1.4},
}


def centre(P, blade, t):
    """A blade's centre line at t (0 base, 1 tip): rising, bending out more towards the tip."""
    bx, h, lean, *_ = blade
    H = P["H"]
    return bx * P["spread"] + lean * H * t ** 1.4, -h * H * t


def joints(P):
    """Joint of each blade segment: where the segment starts on the centre line."""
    J = {"roots": (0, 0)}
    for i, b in enumerate(BLADES):
        n = b[4]
        for k in range(n):
            J[f"b{i}_s{k + 1}"] = centre(P, b, k / n)
    return J


def width(P, t):
    """Half width at t: straight taper base -> tip."""
    return P["w0"] + (P["w1"] - P["w0"]) * t


def part(r, J, i, k):
    b = BLADES[i]
    pid = f"b{i}_s{k + 1}"
    parent = f"b{i}_s{k}" if k else "roots"
    z = i * 3 + k + 1
    return r.part(pid, list(J[pid]), parent=parent, std=f"stem_{k + 1}", z=z, lag=b[5])


def edge(P, b, t, side, back=0.0, scale=1.0):
    """A point on a blade's edge at t (side -1 left, +1 right), optionally pulled back along the blade."""
    eps = 0.01
    x0, y0 = centre(P, b, max(0.0, t - eps))
    x1, y1 = centre(P, b, min(1.0, t + eps))
    L = math.hypot(x1 - x0, y1 - y0) or 1.0
    tx, ty = (x1 - x0) / L, (y1 - y0) / L
    nx, ny = -ty, tx
    x, y = centre(P, b, t)
    w = width(P, t) * scale
    return round(x - tx * back + side * nx * w, 1), round(y - ty * back + side * ny * w, 1)


def fill(b):
    return "$leaf.shade" if b[3] else "$leaf"


def roots(r, J):
    return r.part("roots", list(J["roots"]), z=0)


def draw_rounded(r, J, P):
    roots(r, J).ellipse(0, -5, 15, 7, "$leaf.shade")
    for i, b in enumerate(BLADES):
        n = b[4]
        for k in range(n):
            t0, t1 = k / n, (k + 1) / n
            part(r, J, i, k).capsule(centre(P, b, t0), centre(P, b, t1), round(width(P, t0), 1),
                                     round(width(P, t1), 1), fill(b))


def _back(p, q, f):
    return round(p[0] + (q[0] - p[0]) * f, 1), round(p[1] + (q[1] - p[1]) * f, 1)


def draw_simple(r, J, P):
    roots(r, J).poly([[-15, 0], [-10, -9], [10, -9], [15, 0]], "$leaf.shade")
    for i, b in enumerate(BLADES):
        n = b[4]
        for k in range(n):
            t0, t1 = k / n, (k + 1) / n
            a_l, a_r = (_back(edge(P, b, t0, sd), edge(P, b, max(0, k - 1) / n, sd), 0.15 if k else 0.0) for sd in (-1, 1))
            if k == n - 1:
                pts = [a_l, centre(P, b, 1.0), a_r]
            else:
                cap = edge(P, b, t1, 0, -width(P, t1) * 0.8)
                pts = [a_l, edge(P, b, t1, -1), cap, edge(P, b, t1, 1), a_r]
            if k:
                pts = [a_l, edge(P, b, t0, -1)] + pts[1:-1] + [edge(P, b, t0, 1), a_r]
            part(r, J, i, k).poly([[round(x, 1), round(y, 1)] for x, y in pts], fill(b))
            if k == 0 and not b[3]:
                m0, m1 = centre(P, b, 0.0), centre(P, b, t1)
                r.poly([[round(m0[0], 1), round(m0[1], 1)], [round(m1[0], 1), round(m1[1], 1)],
                        edge(P, b, t1, 1), a_r], "$leaf.shade", stroke="none")


def blade_seg(P, b, t0, t1, back, sc, tip, steps=3):
    left = [edge(P, b, t0 + (t1 - t0) * j / steps, -1, back if j == 0 else 0.0, sc if j == 0 else 1.0)
            for j in range(steps + 1)]
    right = [edge(P, b, t0 + (t1 - t0) * j / steps, 1, back if j == 0 else 0.0, sc if j == 0 else 1.0)
             for j in range(steps + 1)]
    if tip:
        cx, cy = centre(P, b, 1.0)
        return left[:-1] + [(round(cx, 1), round(cy, 1))] + right[:-1][::-1]
    return left + right[::-1]


def draw_professional(r, J, P):
    roots(r, J).path("M-11,0 C-9,-4 -6,-7 0,-7 C6,-7 9,-4 11,0 Z", "$leaf.shade")
    for i, b in enumerate(BLADES):
        n = b[4]
        for k in range(n):
            t0, t1 = k / n, (k + 1) / n
            back = 4.0 if k else 0.0
            sc = 0.97 if k else 1.0
            part(r, J, i, k).poly(blade_seg(P, b, t0, t1, back, sc, k == n - 1), fill(b), smooth=True)
            if k == 0 and not b[3]:
                strip = [edge(P, b, t0 + (t1 - t0) * j / 3, 1, 0.0, 1.0) for j in range(4)]
                inner = [edge(P, b, t0 + (t1 - t0) * j / 3, 1, 0.0, 0.1) for j in range(4)]
                r.poly(strip + inner[::-1], "$leaf.shade", smooth=True, stroke="none")
        if i == 2:
            lo, hi = edge(P, b, 0.4, -1, 0.0, 0.45), edge(P, b, 0.62, -1, 0.0, 0.35)
            lo2, hi2 = edge(P, b, 0.4, -1, 0.0, 0.0), edge(P, b, 0.62, -1, 0.0, 0.0)
            r.poly([lo, hi, hi2, lo2], "$leaf.light", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"leaf": "#5cc46a", "line": "#1f4a24"},
    "simple": {"leaf": "#5cc46a", "line": "#297032"},
    "professional": {"leaf": "#4e9a58", "line": "#1f3e23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Grass", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} tuft of grass, side view: four tapered blades fanning from one "
                             "still base; each blade a stem chain (stem_1 .. stem_3) that bends as it sways, a "
                             "little lag per blade for a ripple.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23h", "grass"),
                    help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        n_parts = len(raw["parts"])
        n_shapes = sum(len(p["shapes"]) for p in raw["parts"])
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"grass-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, f"parts {n_parts} shapes {n_shapes}", "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
