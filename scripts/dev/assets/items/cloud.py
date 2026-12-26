#!/usr/bin/env python3
"""Cloud in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), one piece: the built-in motions float / sway it whole;
- ``PROPS``: proportions per style (lobes along the top, base corners);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the grey (rain cloud) colour variant.

    python scripts/dev/assets/items/cloud.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/cloud.py --style simple --save

Styles differ by construction: rounded = overlapping circles on a pill base (a squeezy toy), soft shade band low
right, no gloss; simple = cut-card cloud, each lobe a few straight facets over a flat base, one straight-chord
shade; professional = real cumulus contour (small and large lobes, flat base), hard underside shade with a
scalloped edge, white gloss streak top left.

size_cm is a stage scale (a sky prop beside people and trees), not a real cumulus (about a kilometre tall: every
other asset in the cast would shrink to a dot).

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="cloud", name="cloud", emoji="2601 FE0F", group="travel_places", subgroup="sky & weather",
            tags=["cloud", "sky", "weather", "cloudy", "overcast"], kind="prop", template="object_rigid",
            size_cm={"h": 250, "w": 520}, drawn="side", main="cloud", tier=1, aliases=["clouds"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"circles": [(-64, -40, 32), (-20, -66, 42), (34, -64, 36), (72, -40, 28)],
                "base": (-70, 72, 28)},
    "simple": {"valleys": [(-100, -8), (-80, -40), (-34, -60), (24, -64), (74, -42), (100, -8)],
               "bulge": [18, 27, 31, 26, 18], "facets": [4, 5, 6, 5, 4], "corner": 10},
    "professional": {"valleys": [(-102, -16), (-86, -38), (-52, -58), (-6, -78), (44, -70), (78, -44), (102, -18)],
                     "bulge": [8, 14, 22, 30, 18, 11], "corner": 15},
}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def arc(a, b, s, n):
    """n + 1 points from a to b on a circle arc bulging outward (left of a -> b in y-down = up) by sagitta s."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    c = math.hypot(dx, dy)
    nx, ny = dy / c, -dx / c
    R = (c * c / 4 + s * s) / (2 * s)
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    cx, cy = mx - nx * (R - s), my - ny * (R - s)
    am = math.atan2(ny, nx)
    half = math.atan2(c / 2, R - s)
    a0 = math.atan2(a[1] - cy, a[0] - cx)
    sgn = 1 if abs(math.remainder(a0 - (am + half), math.tau)) < abs(math.remainder(a0 - (am - half), math.tau)) else -1
    return [(cx + R * math.cos(am + sgn * half * (1 - 2 * i / n)), cy + R * math.sin(am + sgn * half * (1 - 2 * i / n)))
            for i in range(n + 1)]


def contour(P, facets=None, n=10):
    """Top lobes left to right, then the flat base back (its two corners rounded by P["corner"])."""
    v, out = P["valleys"], []
    for i in range(len(v) - 1):
        pts = arc(v[i], v[i + 1], P["bulge"][i], facets[i] if facets else n)
        out += pts if i == 0 else pts[1:]
    k = P["corner"]
    (xr, yr), (xl, yl) = v[-1], v[0]
    if facets:
        return out + [(xr - k * 0.3, -k * 0.5), (xr - k * 1.2, 0), (xl + k * 1.2, 0), (xl + k * 0.3, -k * 0.5)]

    def corner(a, c, b):
        return [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
                 (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]) for t in (0.25, 0.5, 0.75, 1.0)]
    out += corner((xr, yr), (xr + 1, 0), (xr - k * 1.6, 0))
    x0, x1 = xr - k * 1.6, xl + k * 1.6
    steps = max(2, int((x0 - x1) / 8))
    out += [(x0 + (x1 - x0) * i / steps, 0) for i in range(1, steps)]
    out += corner((x1, 0), (xl - 1, 0), (xl, yl))[:-1]
    return out


def joints(P):
    return {"body": (0, 0)}


def draw_rounded(r, J, P):
    x0, x1, br = P["base"]
    part(r, J, "body").capsule((x0, -br), (x1, -br), br, fill="$cloud")
    for cx, cy, cr in P["circles"]:
        r.circle(cx, cy, cr, "$cloud")
    rim, inner = [], []
    for i in range(15):
        t = i / 14
        if t < 0.5:
            rim.append((-30 + (x1 + 30) * t / 0.5, 0))
        else:
            a = math.radians(90 - 80 * (t - 0.5) / 0.5)
            rim.append((x1 + br * math.cos(a), -br + br * math.sin(a)))
    for i, (x, y) in enumerate(rim):
        w = math.sin(math.pi * min(1.0, i / 14 * 1.15)) * 15 if i < 14 else 0
        dx, dy = (0, -1) if i / 14 < 0.5 else (x1 - x, -br - y)
        d = math.hypot(dx, dy) or 1
        inner.append((x + dx / d * w, y + dy / d * w))
    r.poly(rim + inner[::-1][1:-1], "$cloud.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    pts = contour(P, facets=P["facets"])
    part(r, J, "body").poly(pts, "$cloud")
    n_top = sum(P["facets"]) + 1
    start = n_top - 1 - P["facets"][-1] - 1
    shade = pts[start:n_top + 3] + [(-20, 0)]
    r.poly(shade, "$cloud.shade", stroke="none")


def draw_professional(r, J, P):
    pts = contour(P, n=18)
    part(r, J, "body").poly(pts, "$cloud", smooth=False)
    v = P["valleys"]
    xl, xr = v[0][0] + 14, v[-1][0] - 14
    edge = []
    for i in range(49):
        t = i / 48
        x = xl + (xr - xl) * t
        edge.append((x, -(22 + 5 * math.cos(t * math.pi * 6)) * math.sin(math.pi * t) ** 0.4))
    r.poly([(xr, 0), (xl, 0)] + edge, "$cloud.shade", smooth=False, stroke="none")
    gl = arc(v[3], v[4], P["bulge"][3], 12)
    cx, cy = (v[3][0] + v[4][0]) / 2, (v[3][1] + v[4][1]) / 2 + 6
    outer = [(x + (cx - x) * 0.14, y + (cy - y) * 0.14) for x, y in gl[1:6]]
    inner = [(x + (cx - x) * 0.3, y + (cy - y) * 0.3) for x, y in gl[2:5]]
    r.poly(outer + inner[::-1], "$cloud.light", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"cloud": "#ffffff", "line": "#2c3a50"},
    "simple": {"cloud": "#ffffff", "line": "#45546a"},
    "professional": {"cloud": "#eef2f7", "line": "#4a5566"},
}
GREY = {
    "rounded": {"cloud": "#9aa3ad", "line": "#2b3038"},
    "simple": {"cloud": "#9aa3ad", "line": "#454b55"},
    "professional": {"cloud": "#9b9ea3", "line": "#3a3d42"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "big overlapping round puffs on a pill base", "simple": "cut-card puffs of straight facets",
        "professional": "cumulus puffs with a hard underside shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cloud", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "grey", colours=GREY[style])
    r.data["description"] = (f"{style.capitalize()} cloud, side view: {LOOK[style]}, flat base; one piece "
                             "(floats / sways whole); colour variant grey (rain cloud). Stage scale, not real size.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23e", "cloud"),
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
        sheet.save(os.path.join(a.out, f"cloud-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
