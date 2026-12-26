#!/usr/bin/env python3
""""world map" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the folded map), the same in every style;
- ``PROPS``: proportions per style (sheet size, fold depth, corner radius, paper margin);
- ``draw_<style>(r, J, P)``: that style's own construction (its own continent shapes);
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/world_map.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/world_map.py --style simple --save  # check, and save when clear

A paper map folded like a fan (items table: drawn front, views front), standing on its lower fold corners: four
panels, the outer folds forward (full height), the inner folds back (shorter), so the top and bottom edges zigzag.
The two panels facing left catch the light, the two facing right are a shade darker. Light blue sea, green land
drawn once over the open sheet (u, v) and mapped through the folds, cut per panel. One rigid piece (nothing moves).
Rounded = one soft hull, a few big smooth land blobs; simple = cut-card zigzag with small corners, faceted land;
professional = real ratio, a pale paper margin, more detailed coasts, a light crest strip by each forward fold.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet  # noqa: E402

META = dict(id="world_map", name="world map", emoji="1F5FA FE0F", group="travel_places", subgroup="place-map",
            tags=["world map", "map", "atlas", "world", "travel", "geography", "continents", "folded map"],
            kind="object", template="object_rigid", drawn="front", main="sea", tier=1,
            aliases=["map", "atlas", "folded map"])

SKELETON = {"body": (None, 0)}
PANELS = 4

PROPS = {
    "rounded": {"W": 168, "H": 124, "d": 13, "r": 9},
    "simple": {"W": 172, "H": 120, "d": 12, "r": 3},
    "professional": {"W": 176, "H": 118, "d": 10, "r": 1.5, "m": 5},
}


def joints(P):
    return {"body": (0.0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def folds(P):
    """Fold lines left to right: (x, top y, bottom y); even = inner (back, shorter), odd = outer (forward)."""
    W, H, d = P["W"], P["H"], P["d"]
    out = []
    for k in range(PANELS + 1):
        x = -W / 2 + W * k / PANELS
        out.append((x, -H + d, -d) if k % 2 == 0 else (x, -H, 0.0))
    return out


def hull_pts(P):
    f = folds(P)
    return [(x, t) for x, t, _ in f] + [(x, b) for x, _, b in reversed(f)]


def panel_quads(P, inset=0.0):
    """Each panel's quad (convex), optionally inset vertically by ``inset`` px (the paper margin)."""
    f = folds(P)
    return [[(a[0], a[1] + inset), (b[0], b[1] + inset), (b[0], b[2] - inset), (a[0], a[2] - inset)]
            for a, b in zip(f, f[1:])]


def to_rig(P, u, v, inset=0.0):
    """Open-sheet (u, v) in 0..1 -> rig px through the folds (straight per panel)."""
    f = folds(P)
    x = -P["W"] / 2 + u * P["W"]
    k = min(PANELS - 1, max(0, int(u * PANELS)))
    a, b = f[k], f[k + 1]
    t = (x - a[0]) / (b[0] - a[0])
    top = a[1] + (b[1] - a[1]) * t + inset
    bot = a[2] + (b[2] - a[2]) * t - inset
    return (round(x, 2), round(top + v * (bot - top), 2))


def densify(pts, step=0.012):
    out = []
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        n = max(1, int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) / step))
        out += [(a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n) for j in range(n)]
    return out


def chaikin(pts, rounds=3):
    for _ in range(rounds):
        nxt = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            nxt += [(0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]),
                    (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1])]
        pts = nxt
    return pts


def grow(uv, k):
    """A land shape scaled about its centre (chunkier blobs)."""
    cu = sum(u for u, _ in uv) / len(uv)
    cv = sum(v for _, v in uv) / len(uv)
    return [(cu + (u - cu) * k, cv + (v - cv) * k) for u, v in uv]


def land(r, P, shapes, fill, inset=0.0, smooth=0, least=9.0):
    """Each land shape (u, v) mapped through the folds and cut per panel: lit panels in $land, the shaded ones in
    $land.shade (stroke none: the hull carries the outline)."""
    quads = panel_quads(P, inset)
    for uv in shapes:
        if smooth:
            uv = chaikin(uv, smooth)
        pts = [to_rig(P, u, v, inset) for u, v in densify(uv)]
        for k, q in enumerate(quads):
            piece = clip(pts, q)
            if len(piece) < 3:
                continue
            xs = [p[0] for p in piece]
            ys = [p[1] for p in piece]
            if max(xs) - min(xs) < least * 0.5 or max(ys) - min(ys) < least * 0.5:
                continue
            r.poly(piece, fill if k % 2 == 0 else fill + ".shade", stroke="none")


def shade_panels(r, P, hull, fill, inset=0.0):
    """The right-facing panels (odd) in the shade tone, cut to the hull so they keep its corners."""
    for k, q in enumerate(panel_quads(P, inset)):
        if k % 2:
            piece = clip(hull, q) if not inset else q
            if len(piece) >= 3:
                r.poly(piece, fill + ".shade", stroke="none")


LAND_ROUNDED = [
    [(0.05, 0.20), (0.16, 0.12), (0.29, 0.15), (0.30, 0.26), (0.22, 0.38), (0.15, 0.44), (0.09, 0.34)],
    [(0.17, 0.52), (0.27, 0.52), (0.30, 0.62), (0.24, 0.80), (0.20, 0.86), (0.17, 0.68)],
    [(0.43, 0.18), (0.58, 0.12), (0.78, 0.12), (0.94, 0.22), (0.88, 0.36), (0.74, 0.44), (0.60, 0.36),
     (0.46, 0.32)],
    [(0.42, 0.42), (0.56, 0.42), (0.61, 0.52), (0.54, 0.74), (0.49, 0.74), (0.44, 0.56)],
    [(0.76, 0.64), (0.90, 0.62), (0.93, 0.74), (0.84, 0.80), (0.76, 0.75)],
]


def draw_rounded(r, J, P):
    part(r, J, "body")
    hull = even(fillet(hull_pts(P), P["r"]), 3)
    r.poly(hull, "$sea", smooth=True)
    shade_panels(r, P, hull, "$sea")
    land(r, P, [grow(uv, 1.14) for uv in LAND_ROUNDED], "$land", inset=6, smooth=3)


LAND_SIMPLE = [
    [(0.05, 0.20), (0.15, 0.12), (0.30, 0.14), (0.31, 0.24), (0.24, 0.32), (0.20, 0.42), (0.14, 0.44),
     (0.08, 0.32)],
    [(0.18, 0.52), (0.28, 0.52), (0.31, 0.62), (0.25, 0.78), (0.21, 0.87), (0.18, 0.68)],
    [(0.44, 0.18), (0.56, 0.11), (0.74, 0.11), (0.93, 0.20), (0.90, 0.32), (0.78, 0.38), (0.72, 0.46),
     (0.64, 0.36), (0.47, 0.33)],
    [(0.43, 0.42), (0.56, 0.41), (0.61, 0.51), (0.55, 0.62), (0.52, 0.75), (0.48, 0.70), (0.44, 0.55)],
    [(0.77, 0.64), (0.89, 0.61), (0.93, 0.72), (0.86, 0.79), (0.77, 0.75)],
]


def draw_simple(r, J, P):
    part(r, J, "body")
    hull = fillet(hull_pts(P), P["r"], n=2)
    r.poly(hull, "$sea")
    shade_panels(r, P, hull, "$sea")
    land(r, P, LAND_SIMPLE, "$land", inset=6)


LAND_PRO = [
    [(0.04, 0.20), (0.10, 0.14), (0.18, 0.12), (0.24, 0.16), (0.27, 0.13), (0.30, 0.19), (0.27, 0.25),
     (0.24, 0.30), (0.21, 0.36), (0.19, 0.42), (0.16, 0.45), (0.14, 0.40), (0.11, 0.33), (0.07, 0.29)],
    [(0.27, 0.06), (0.34, 0.05), (0.36, 0.11), (0.31, 0.17), (0.27, 0.12)],
    [(0.19, 0.50), (0.25, 0.50), (0.30, 0.56), (0.31, 0.62), (0.27, 0.70), (0.24, 0.80), (0.21, 0.90),
     (0.20, 0.80), (0.18, 0.64), (0.17, 0.56)],
    [(0.45, 0.20), (0.49, 0.15), (0.56, 0.12), (0.66, 0.09), (0.78, 0.10), (0.90, 0.15), (0.94, 0.22),
     (0.90, 0.28), (0.84, 0.33), (0.80, 0.40), (0.75, 0.44), (0.72, 0.40), (0.69, 0.48), (0.66, 0.42),
     (0.61, 0.38), (0.55, 0.36), (0.50, 0.33), (0.46, 0.28)],
    [(0.41, 0.19), (0.44, 0.17), (0.44, 0.24), (0.41, 0.25)],
    [(0.89, 0.30), (0.92, 0.27), (0.93, 0.36), (0.90, 0.38)],
    [(0.44, 0.40), (0.50, 0.39), (0.56, 0.40), (0.60, 0.46), (0.62, 0.52), (0.58, 0.58), (0.56, 0.66),
     (0.52, 0.74), (0.49, 0.72), (0.47, 0.60), (0.43, 0.52), (0.42, 0.45)],
    [(0.59, 0.64), (0.61, 0.62), (0.61, 0.70), (0.59, 0.71)],
    [(0.77, 0.64), (0.82, 0.60), (0.85, 0.63), (0.90, 0.62), (0.93, 0.70), (0.89, 0.77), (0.83, 0.77),
     (0.77, 0.73)],
]


def draw_professional(r, J, P):
    part(r, J, "body")
    hull = fillet(hull_pts(P), P["r"], n=2)
    r.poly(hull, "$paper")
    m = P["m"]
    shade_panels(r, P, hull, "$paper")
    for k, q in enumerate(panel_quads(P, m)):
        x0, x1 = q[0][0] + (m if k == 0 else 0), q[1][0] - (m if k == PANELS - 1 else 0)
        f = lambda x, i, j: q[i][1] + (q[j][1] - q[i][1]) * (x - q[0][0]) / (q[1][0] - q[0][0])
        sea = [(x0, f(x0, 0, 1)), (x1, f(x1, 0, 1)), (x1, f(x1, 3, 2)), (x0, f(x0, 3, 2))]
        r.poly(sea, "$sea" if k % 2 == 0 else "$sea.shade", stroke="none")
        if k % 2 == 0:
            w = 3.2
            r.poly([(x1 - w, f(x1 - w, 0, 1)), (x1, f(x1, 0, 1)), (x1, f(x1, 3, 2)), (x1 - w, f(x1 - w, 3, 2))],
                   "$sea.light", stroke="none")
    land(r, P, LAND_PRO, "$land", inset=m + 3, smooth=2)


COLOURS = {
    "rounded": {"sea": "#6cc0ff", "land": "#5cc46a", "line": "#123a5e"},
    "simple": {"sea": "#62b6f2", "land": "#5cc46a", "line": "#215a86"},
    "professional": {"sea": "#86b8de", "land": "#6aa86a", "paper": "#f3ecd9", "line": "#2e4f6c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("World map", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    meta = dict(META)
    meta["size_cm"] = {"h": 21, "w": round(21 * P["W"] / P["H"], 1), "d": 3}
    r.asset(style=style, **meta)
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} world map, front view: {look} paper map folded like a fan in "
                             "four panels (the right-facing ones a shade darker), light blue sea, green "
                             "continents. One rigid piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "world_map"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"world_map-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
