#!/usr/bin/env python3
""""cookie" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the disc's centre, standing on its edge on y 0), shade (steady: the shade
  stays lower right while spin turns the cookie), chips (the chocolate chips over the shade); the same in every
  style;
- ``PROPS``: per style the disc radius, edge wobble / facets, bite size and chip size;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the whole / bitten states + the double chocolate variant.

    python scripts/dev/assets/items/cookie.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/cookie.py --style simple --save

A round chocolate chip cookie seen face-on, standing on its edge: golden-brown dough disc, dark chips. State
"bitten" swaps the disc for one with a scalloped bite out of the upper right (the chips sit clear of it).
Rounded = a puffy toy disc with a gently lumpy edge, chunky round chips, one soft shade crescent low right;
simple = a cut-card 12-facet disc, angular chip chunks, one straight-chord shade; professional = a real-ratio disc
with a slightly uneven edge, a darker baked rim band, a few crack creases, small chips, hard shade + a light
streak top left.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, ellipse_points, even, soft  # noqa: E402

META = dict(id="cookie", name="cookie", emoji="1F36A", group="food_drink", subgroup="food-sweet",
            tags=["cookie", "biscuit", "chocolate chip", "sweet", "snack", "dessert", "baked", "treat"],
            kind="food", template="object_rigid", drawn="side", main="dough", tier=1,
            aliases=["biscuit", "chocolate chip cookie"])

SKELETON = {"body": (None, 0, None), "shade": ("body", 1, True), "chips": ("body", 2, None)}

PROPS = {
    "rounded": {"R": 68, "wob": 0.02, "lobes": 7, "bite": 0.22, "chip": 0.12},
    "simple": {"R": 68, "n": 12, "bite": 0.22, "chip": 0.12},
    "professional": {"R": 70, "wob": 0.012, "lobes": 9, "bite": 0.2, "chip": 0.085, "rim": 0.09},
}
SIZE = {"h": 8.0, "w": 8.0, "d": 1.2}

BITES = [(-58, 0.06), (-38, 0.1), (-18, 0.06)]
CHIPS = [(-0.4, -0.28, 20), (0.02, -0.6, -15), (0.18, -0.12, 40), (-0.6, 0.1, -30), (-0.22, 0.42, 10),
         (0.36, 0.38, -40), (-0.12, -0.02, 70), (0.08, 0.72, 25)]

COLOURS = {
    "rounded": {"dough": "#e8a040", "chip": "#5d4037", "line": "#5a3410"},
    "simple": {"dough": "#e8a04e", "chip": "#6b4430", "line": "#8a5a20"},
    "professional": {"dough": "#cf9f6e", "chip": "#5a3a26", "line": "#553a20"},
}
DOUBLE = {
    "rounded": {"dough": "#8a5230", "chip": "#fff3dc", "line": "#3a1e0c"},
    "simple": {"dough": "#8a5230", "chip": "#fff3dc", "line": "#53311d"},
    "professional": {"dough": "#7a4b2e", "chip": "#f8efdc", "line": "#3a2414"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    c = (0, -P["R"])
    return {"body": c, "shade": c, "chips": c}


def part(r, J, pid):
    parent, z, steady = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z, steady=steady)


def _ray_poly(c, a, poly):
    """Distances along the ray from c at angle a (radians) to every crossing with poly's edges."""
    dx, dy = math.cos(a), math.sin(a)
    out = []
    for i in range(len(poly)):
        p, q = poly[i - 1], poly[i]
        ex, ey = q[0] - p[0], q[1] - p[1]
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        wx, wy = p[0] - c[0], p[1] - c[1]
        t = (wx * ey - wy * ex) / den
        u = (wx * dy - wy * dx) / den
        if t > 0 and -1e-9 <= u <= 1 + 1e-9:
            out.append(t)
    return out


def bitten(outer, bites, c, samples=1440, corners=False):
    """The outline ``outer`` (star-shaped round c) with the convex ``bites`` polygons taken out: sampled along
    rays from c (each ray stops where it enters the first bite). corners: collinear runs collapse to their
    corners (faceted outlines)."""
    pts = []
    for i in range(samples):
        a = math.tau * i / samples
        far = max(_ray_poly(c, a, outer))
        for b in bites:
            hits = _ray_poly(c, a, b)
            if len(hits) >= 2:
                far = min(far, min(hits))
        pts.append((c[0] + far * math.cos(a), c[1] + far * math.sin(a)))
    if not corners:
        return [(round(x, 2), round(y, 2)) for x, y in pts]
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        cr = (p[0] - a[0]) * (b[1] - p[1]) - (p[1] - a[1]) * (b[0] - p[0])
        if abs(cr) > 0.02:
            out.append((round(p[0], 2), round(p[1], 2)))
    return out


def bite_polys(P, n, grow=0.0):
    R = P["R"]
    out = []
    for ang, push in BITES:
        a = math.radians(ang)
        cx, cy = (1 + push) * R * math.cos(a), -R + (1 + push) * R * math.sin(a)
        out.append(ellipse_points(cx, cy, P["bite"] * R + grow, P["bite"] * R + grow, n, ang))
    return out


def wobbly(P, n=180):
    R = P["R"]
    return [(R * (1 + P["wob"] * math.sin(P["lobes"] * t + 0.6)) * math.cos(t),
             -R + R * (1 + P["wob"] * math.sin(P["lobes"] * t + 0.6)) * math.sin(t))
            for t in (math.tau * i / n for i in range(n))]


def chip_spots(P):
    R = P["R"]
    return [(x * R, -R + y * R, tilt) for x, y, tilt in CHIPS]


def rot(pts, cx, cy, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)) for x, y in pts]


def states(r):
    r.state("whole", {"body": {"swap": "plain"}, "shade": {"swap": "plain"}})
    r.state("bitten", {"body": {"swap": "bitten"}, "shade": {"swap": "bitten"}})


def draw_rounded(r, J, P):
    R = P["R"]
    outer = wobbly(P)
    part(r, J, "body")
    r.poly(even(outer, 4), "$dough", smooth=True)
    r.draw("bitten")
    r.poly(even(bitten(outer, bite_polys(P, 40), (0, -R)), 4), "$dough", smooth=True)
    r.draw()
    part(r, J, "shade")
    for d in (None, "bitten"):
        r.draw(d)
        r.poly(crescent(0, -R, R - 5, R - 5, 5, 115, 13), "$dough.shade", smooth=True, stroke="none")
    r.draw()
    part(r, J, "chips")
    k = P["chip"] * R
    for x, y, tilt in chip_spots(P):
        blob = rot([(-k, -k * 0.3), (-k * 0.4, -k * 0.95), (k * 0.6, -k * 0.75), (k, k * 0.1), (k * 0.4, k * 0.85),
                    (-k * 0.7, k * 0.7)], x, y, tilt)
        r.poly(soft(blob, k * 0.45, 18), "$chip", smooth=True, stroke="none")


def draw_simple(r, J, P):
    R, n = P["R"], P["n"]
    outer = ellipse_points(0, -R, R, R, n, 15)
    part(r, J, "body")
    r.poly(outer, "$dough")
    r.draw("bitten")
    r.poly(bitten(outer, bite_polys(P, 7), (0, -R), corners=True), "$dough")
    r.draw()
    part(r, J, "shade")
    inner = ellipse_points(0, -R, R - 2.5, R - 2.5, n, 15)
    a, b = (-R * 0.55, R * 0.05), (R * 1.05, -R * 1.55)
    _, dark = chord_split(inner, a, b, least=6)
    r.poly(dark, "$dough.shade", stroke="none")
    r.draw("bitten")
    _, dark = chord_split(bitten(inner, bite_polys(P, 7, 2.5), (0, -R), corners=True), a, b, least=6)
    r.poly(dark, "$dough.shade", stroke="none")
    r.draw()
    part(r, J, "chips")
    k = P["chip"] * R
    for x, y, tilt in chip_spots(P):
        r.poly(rot([(-k, -k * 0.2), (-k * 0.2, -k * 0.9), (k * 0.85, -k * 0.5), (k * 0.7, k * 0.7), (-k * 0.5, k * 0.8)],
                   x, y, tilt), "$chip", stroke="none")


def draw_professional(r, J, P):
    R = P["R"]
    outer = wobbly(P)
    part(r, J, "body")
    r.poly(even(outer, 3), "$dough", smooth=True)
    r.draw("bitten")
    r.poly(even(bitten(outer, bite_polys(P, 48), (0, -R)), 2.5), "$dough", smooth=True)
    r.draw()
    part(r, J, "shade")
    for d in (None, "bitten"):
        r.draw(d)
        r.poly(crescent(0, -R, R - 2, R - 2, 0, 125, R * P["rim"] + 5), "$dough.shade", smooth=True, stroke="none")
        for (x0, y0), (x1, y1), w in (((-0.15, -0.35), (0.15, -0.28), 2.4), ((-0.45, 0.28), (-0.2, 0.2), 2.2),
                                      ((0.22, 0.12), (0.5, 0.05), 2.2)):
            ax, ay, bx, by = x0 * R, -R + y0 * R, x1 * R, -R + y1 * R
            mx, my = (ax + bx) / 2, (ay + by) / 2 + 2
            L = math.hypot(bx - ax, by - ay)
            nx, ny = -(by - ay) / L * w, (bx - ax) / L * w
            r.poly([(ax, ay), (mx + nx, my + ny), (bx, by), (mx - nx * 0.3, my - ny * 0.3)], "$dough.shade",
                   stroke="none")
        r.ellipse(-R * 0.5, -R - R * 0.52, 3.6, 16, "$dough.light", rotate=48, stroke="none")
    r.draw()
    part(r, J, "chips")
    k = P["chip"] * R
    for x, y, tilt in chip_spots(P):
        drop = rot([(-k, k * 0.55), (-k * 0.75, -k * 0.35), (-k * 0.1, -k * 0.85), (k * 0.7, -k * 0.45),
                    (k * 0.95, k * 0.45), (0, k * 0.75)], x, y, tilt)
        r.poly(soft(drop, k * 0.3, 16), "$chip", smooth=True, stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "puffy toy disc with a lumpy edge and chunky round chips",
        "simple": "cut-card twelve-sided disc with angular chip chunks",
        "professional": "real-ratio disc with a baked rim, crack creases, small chips and a light streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cookie", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    states(r)
    r.variant("colour", "double_chocolate", colours=DOUBLE[style])
    r.data["description"] = (f"{style.capitalize()} round chocolate chip cookie seen face-on, standing on its "
                             f"edge: {LOOK[style]}; states whole / bitten (a bite out of the upper right); colour "
                             f"variant double chocolate.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "cookie"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cookie-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
