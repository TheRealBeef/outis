#!/usr/bin/env python3
"""Potato in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A whole potato lying on its side: a
lumpy long oval, flatter underneath, tan skin with a few eyes (dimples) and freckles. One piece (food: pulse
by default).

- ``SKELETON``: body (root, on y 0), the same in every style;
- ``PROPS``: proportions per style (length, height, lumps, bottom flatness, end bulge);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the red-skin colour variant.

    python scripts/dev/assets/items/potato.py                        # every style: check sheets
    python scripts/dev/assets/items/potato.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the middle. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="potato", name="potato", emoji="1F954", group="food_drink", subgroup="food-vegetable", tier=1,
            tags=["potato", "vegetable", "food", "brown", "spud", "root"], kind="food", template="object_rigid",
            drawn="side", main="potato")
SIZE = {"h": 6, "w": 10, "d": 6.5}

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"W": 84, "H": 100, "lumps": ((2, 0.03, 0.6), (3, 0.03, 1.9), (5, 0.012, 0.4)), "flat": 0.75,
                "egg": 0.05, "tilt": 0},
    "simple": {"W": 86, "H": 100, "lumps": ((2, 0.03, 0.6), (3, 0.035, 1.9), (5, 0.018, 0.4)), "flat": 0.55,
               "egg": 0.08, "tilt": 0},
    "professional": {"W": 88, "H": 96, "lumps": ((2, 0.035, 0.6), (3, 0.04, 1.9), (5, 0.022, 0.4),
                                                 (7, 0.01, 2.2)), "flat": 0.6, "egg": 0.1, "tilt": 0},
}
N = 72


def outline_pts(P, n=N):
    """Clockwise (y down) outline from the right end: down round the bottom, the left end, back over the top."""
    W, H = P["W"], P["H"]
    raw = []
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s = math.cos(a), math.sin(a)
        k = 1 + sum(amp * math.cos(h * a + ph) for h, amp, ph in P["lumps"])
        sy = s ** P["flat"] if s > 0 else s
        fat = 1 + P["egg"] * (-c)
        raw.append((W * c * k, H / 2 * sy * k * fat))
    lo, hi = min(y for _, y in raw), max(y for _, y in raw)
    x0, x1 = min(x for x, _ in raw), max(x for x, _ in raw)
    kk = H / (hi - lo)
    return [(round(x - (x0 + x1) / 2, 2), round((y - hi) * kk, 2)) for x, y in raw]


def joints(P):
    return {"body": (0, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def centre(P):
    pts = outline_pts(P)
    return (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))


def shade_band(P, f0, f1, k, inset=0.0, towards=(0.0, 0.0)):
    """A crescent hugging the outline from f0 to f1 (fractions of the outline from the right end, clockwise), the
    inner edge pulled towards the centre (+ towards) by (1 - k) at the middle, tapering to nothing at both ends."""
    pts = outline_pts(P)
    n = len(pts)
    cx, cy = centre(P)
    c = (cx + towards[0], cy + towards[1])
    idx = list(range(round(f0 * n), round(f1 * n) + 1))
    rim, inner = [], []
    m = len(idx) - 1
    for j, i in enumerate(idx):
        x, y = pts[i % n]
        dx, dy = c[0] - x, c[1] - y
        d = math.hypot(dx, dy) or 1
        x, y = x + dx / d * inset, y + dy / d * inset
        t = math.sin(math.pi * j / m)
        rim.append((round(x, 2), round(y, 2)))
        inner.append((round(x + (c[0] - x) * (1 - k) * t, 2), round(y + (c[1] - y) * (1 - k) * t, 2)))
    return rim + list(reversed(inner[1:-1]))


def at(P, fx, fy):
    """A point inside the potato: fx across (-1 left .. 1 right), fy down (0 top .. 1 ground)."""
    return (round(fx * P["W"], 2), round(-P["H"] * (1 - fy), 2))


EYES = ((-0.5, 0.36, -20), (0.08, 0.26, 10), (0.52, 0.42, 30), (-0.12, 0.6, -8))
FRECKLES = ((-0.28, 0.5), (0.3, 0.6), (0.62, 0.24), (-0.66, 0.6))


def lens(c, length, width, ang):
    """A small lens / crescent mark (a dimple) centred at c."""
    a = math.radians(ang)
    ca, sa = math.cos(a), math.sin(a)
    pts = []
    for j in range(9):
        u = -1 + 2 * j / 8
        v = -(1 - u * u) * width / 2
        pts.append((u * length / 2, v))
    for j in range(7, 0, -1):
        u = -1 + 2 * j / 8
        v = (1 - u * u) * width / 2 * 0.2
        pts.append((u * length / 2, v))
    return [(round(c[0] + u * ca - v * sa, 2), round(c[1] + u * sa + v * ca, 2)) for u, v in pts]


def draw_rounded(r, J, P):
    part(r, J, "body").poly(even(outline_pts(P, 90), 3), "$potato", smooth=True)
    r.poly(shade_band(P, -0.04, 0.3, 0.7, inset=5, towards=(-14, -14)), "$potato.shade", smooth=True,
           stroke="none")
    for fx, fy, ang in EYES[:3]:
        cx, cy = at(P, fx, fy)
        a = math.radians(ang)
        r.capsule([round(cx - 5 * math.cos(a), 2), round(cy - 5 * math.sin(a), 2)],
                  [round(cx + 5 * math.cos(a), 2), round(cy + 5 * math.sin(a), 2)], 2.8, fill="$potato.shade",
                  stroke="none")
    for fx, fy in FRECKLES[:3]:
        x, y = at(P, fx, fy)
        r.ellipse(x, y, 3.2, 2.6, "$potato.shade", stroke="none")


FACETS = (0, 6, 12, 18, 24, 31, 37, 43, 49, 55, 61, 67)


def _hull(pts):
    """Convex hull (clockwise in y-down, like the outline), start order kept from the lowest-x point."""
    ps = sorted(set(pts))

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for q in ps:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(ps):
        while len(up) >= 2 and cross(up[-2], up[-1], q) <= 0:
            up.pop()
        up.append(q)
    return lo[:-1] + up[:-1]


def draw_simple(r, J, P):
    W, H = P["W"], P["H"]
    pts = outline_pts(P)
    body = _hull([pts[i] for i in FACETS])
    part(r, J, "body").poly(body, "$potato")
    _, dark = chord_split(body, (-W * 1.1, -H * 0.02), (W * 1.1, -H * 0.5), least=6)
    if dark:
        r.poly(dark, "$potato.shade", stroke="none")
    for fx, fy, ang in EYES[:3]:
        cx, cy = at(P, fx, fy)
        a = math.radians(ang)
        ca, sa = math.cos(a), math.sin(a)
        q = [(-6, -2.4), (6, -2.4), (4, 2.4), (-4, 2.4)]
        r.poly([(round(cx + u * ca - v * sa, 2), round(cy + u * sa + v * ca, 2)) for u, v in q],
               "$potato.shade", stroke="none")
    for fx, fy in FRECKLES[:3]:
        x, y = at(P, fx, fy)
        r.poly([(x - 3, y - 2.5), (x + 3, y - 2.5), (x + 3, y + 2.5), (x - 3, y + 2.5)], "$potato.shade",
               stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body").poly(even(outline_pts(P, 96), 2.5), "$potato", smooth=True)
    r.poly(shade_band(P, -0.1, 0.4, 0.66, inset=1.2, towards=(-14, -16)), "$potato.shade", smooth=True,
           stroke="none")
    gx, gy = at(P, -0.42, 0.2)
    r.ellipse(gx, gy, P["W"] * 0.2, P["H"] * 0.055, "$potato.light", rotate=-14, stroke="none")
    for fx, fy, ang in EYES:
        r.poly(lens(at(P, fx, fy), 9, 3.4, ang), "$potato.shade", stroke="none")
    for fx, fy in FRECKLES:
        x, y = at(P, fx, fy)
        r.ellipse(x, y, 1.6, 1.3, "$potato.shade", stroke="none")


COLOURS = {
    "rounded": {"potato": "#dca456", "line": "#5a3812"},
    "simple": {"potato": "#d6a058", "line": "#7f5a26"},
    "professional": {"potato": "#c99a62", "line": "#513d26"},
}
RED = {
    "rounded": {"potato": "#d0584a", "line": "#561812"},
    "simple": {"potato": "#cc5a4c", "line": "#7e3128"},
    "professional": {"potato": "#a9544a", "line": "#45201c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one fat soft lumpy hull with a soft lower-right shade, pill eyes and freckle dots",
        "simple": "a faceted lumpy body with one straight-chord shade, square eye notches and freckle chips",
        "professional": "a real lumpy contour with a hard underside shade, a light skin streak, crescent eye "
                        "dimples and fine freckles"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Potato", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.variant("colour", "red", colours=RED[style])
    r.data["description"] = (f"{style.capitalize()} potato lying on its side: {LOOK[style]}; one piece "
                             "(pulses as food); colour variant red (red-skinned; tan default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "potato"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"potato-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
