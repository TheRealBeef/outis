#!/usr/bin/env python3
"""watermelon (a half-moon slice standing on its rind, cut face up) in every style from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: rind, pale band, flesh and seeds in one piece), the same in every style;
- ``PROPS``: proportions per style (half width, depth, rind / pale band thickness, seed size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the yellow-flesh colour variant.

    python scripts/dev/assets/items/watermelon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/watermelon.py --style simple --save

Styles differ by shape language: rounded = one soft half-moon hull with a thick green rind, soft-cornered flesh,
round seeds, a soft shade crescent on the lower-right rind; simple = faceted half-moon (straight cuts along the
arc), diamond seeds, one straight-chord shade on the lower right; professional = real-ratio slice with a thin
rind, a pale band, teardrop seeds pointing to the centre, hard shade along the lower right + one white gloss
streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="watermelon", name="watermelon", emoji="1F349", group="food_drink", subgroup="food-fruit",
            tags=["watermelon", "melon", "fruit", "slice", "food", "summer", "healthy"], kind="food",
            template="object_rigid", drawn="side", main="flesh", tier=1, aliases=["melon slice"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"R": 104, "H": 100, "rind": 17, "pale": 8, "seed": 11, "size": {"h": 12, "w": 25, "d": 3}},
    "simple": {"R": 104, "H": 98, "rind": 13, "pale": 7, "seed": 11, "n": 9, "size": {"h": 12, "w": 25, "d": 3}},
    "professional": {"R": 106, "H": 96, "rind": 9, "pale": 7, "seed": 10, "size": {"h": 12, "w": 26, "d": 3}},
}

SEEDS = [(28, 0.5), (62, 0.62), (100, 0.55), (138, 0.6), (150, 0.5), (90, 0.25), (45, 0.22), (128, 0.28)]


def joints(P):
    return {"body": (0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def arc(rx, ry, a0=0.0, a1=180.0, n=24, cy=None, P=None):
    """Points along the lower half-ellipse (centre on the cut line y -H), angle 0 = right end, 90 = bottom."""
    cy = -P["H"] if cy is None else cy
    return [(rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def seed_at(P, a, k, inset):
    """Seed centre and its angle (pointing to the cut-line centre)."""
    rx, ry = P["R"] - inset, P["H"] - inset
    x = rx * k * math.cos(math.radians(a))
    y = -P["H"] + ry * k * math.sin(math.radians(a)) + 4
    return x, y, math.degrees(math.atan2(y + P["H"], x))


def soft_half(rx, ry, cy, corner, n=26):
    """A half-moon with soft top corners: the arc, then the cut line pulled in by ``corner`` at both ends."""
    pts = arc(rx, ry, 4, 176, n, cy=cy)
    top = [(-rx + corner * 0.9, cy - 0.5)] + [(-rx + corner + (2 * rx - 2 * corner) * i / 8, cy - 1)
                                              for i in range(1, 8)] + [(rx - corner * 0.9, cy - 0.5)]
    return pts + top


def draw_rounded(r, J, P):
    R, H, t, p = P["R"], P["H"], P["rind"], P["pale"]
    cy = -H
    part(r, J, "body")
    r.poly(soft_half(R, H, cy, 10), "$rind", smooth=True)
    r.poly(crescent(0, cy, R - 4, H - 4, 30, 150, 8), "$rind.shade", smooth=True, stroke="none")
    r.poly(soft_half(R - t, H - t, cy, 6), "$pale", smooth=True, stroke="none")
    r.poly(soft_half(R - t - p, H - t - p, cy, 5), "$flesh", smooth=True, stroke="none")
    s = P["seed"]
    for a, k in SEEDS[:6]:
        x, y, ang = seed_at(P, a, k, t + p)
        r.ellipse(x, y, s * 0.42, s * 0.6, "$seed", rotate=ang - 90, stroke="none")


def facet_half(rx, ry, cy, n):
    return [(rx * math.cos(math.radians(180.0 * i / n)), cy + ry * math.sin(math.radians(180.0 * i / n)))
            for i in range(n + 1)]


def draw_simple(r, J, P):
    R, H, t, p, n = P["R"], P["H"], P["rind"], P["pale"], P["n"]
    cy = -H
    part(r, J, "body")
    rind = facet_half(R, H, cy, n)
    r.poly(rind, "$rind")
    pale = facet_half(R - t, H - t, cy, n)
    r.poly(pale, "$pale", stroke="none")
    flesh = facet_half(R - t - p, H - t - p, cy, n)
    _, dark = chord_split(flesh, (-R * 0.2, -H * 0.12), (R * 0.8, -H * 0.96), least=6)
    r.poly(flesh, "$flesh", stroke="none")
    if dark:
        r.poly(dark, "$flesh.shade", stroke="none")
    s = P["seed"]
    for a, k in SEEDS[:6]:
        x, y, ang = seed_at(P, a, k, t + p)
        ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        L, W = s * 0.62, s * 0.36
        r.poly([(x + ca * L, y + sa * L), (x - sa * W, y + ca * W), (x - ca * L, y - sa * L), (x + sa * W, y - ca * W)],
               "$seed", stroke="none")


def teardrop(x, y, ang, L, W):
    """Teardrop pointing along ``ang`` (towards the centre of the cut line is ang + 180)."""
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    pts = []
    for i in range(12):
        u = 2 * math.pi * i / 12
        px = L * math.cos(u)
        py = W * math.sin(u) * (0.35 + 0.65 * (1 - math.cos(u)) / 2)
        pts.append((x + px * ca - py * sa, y + px * sa + py * ca))
    return pts


def draw_professional(r, J, P):
    R, H, t, p = P["R"], P["H"], P["rind"], P["pale"]
    cy = -H
    part(r, J, "body")
    r.poly(soft_half(R, H, cy, 3, n=30), "$rind", smooth=True)
    r.poly(crescent(0, cy, R - 2, H - 2, 25, 140, 4), "$rind.shade", smooth=True, stroke="none")
    r.poly(soft_half(R - t, H - t, cy, 2, n=30), "$pale", smooth=True)
    fx, fy = R - t - p, H - t - p
    r.poly(soft_half(fx, fy, cy, 2, n=30), "$flesh", smooth=True)
    r.poly(crescent(0, cy, fx - 1.5, fy - 1.5, 20, 125, 13), "$flesh.shade", smooth=True, stroke="none")
    s = P["seed"]
    for a, k in SEEDS:
        x, y, ang = seed_at(P, a, k, t + p)
        r.poly(teardrop(x, y, ang + 180, s * 0.55, s * 0.36), "$seed", smooth=True, stroke="none")
    r.ellipse(-fx * 0.6, cy + fy * 0.15, 15, 3.2, "#ffffff", rotate=-8, stroke="none")


COLOURS = {
    "rounded": {"flesh": "#e8443a", "pale": "#eefad2", "rind": "#3fae55", "seed": "#2b2118", "line": "#5d1b17"},
    "simple": {"flesh": "#e8443a", "pale": "#eefad2", "rind": "#4cb85e", "seed": "#3a2a22", "line": "#94261f"},
    "professional": {"flesh": "#d9534a", "pale": "#e9f2d2", "rind": "#3f8a4a", "seed": "#2a2220",
                     "line": "#55201c"},
}
YELLOW = {
    "rounded": {"flesh": "#ffd23f", "line": "#5a3a10"},
    "simple": {"flesh": "#ffd23f", "line": "#8c6512"},
    "professional": {"flesh": "#e2b843", "line": "#5a4518"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft half-moon with a thick green rind and round seeds", "simple": "faceted half-moon with "
        "straight cuts and diamond seeds", "professional": "real-ratio slice with a thin rind, a pale band and "
        "teardrop seeds"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Watermelon", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "yellow", colours=YELLOW[style])
    r.data["description"] = (f"{style.capitalize()} watermelon slice standing on its rind, cut face up: "
                             f"{LOOK[style]}; colour variant yellow (yellow flesh).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "watermelon"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"watermelon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
