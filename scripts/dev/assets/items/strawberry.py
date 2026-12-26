#!/usr/bin/env python3
"""Strawberry in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the berry, tip on y 0) + cap_back (far sepals, behind) + cap (near sepals, in front)
  + prop (the stem, sways), the same in every style;
- ``PROPS``: proportions per style (half width, berry height, plumpness, cap / stem size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/strawberry.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/strawberry.py --style simple --save

Styles differ by shape language: rounded = plump soft heart-cone, bean seeds, soft sepal ruff, lower-right
shade crescent, no gloss; simple = faceted cone (straight sides between corners), diamond seeds, kite sepals,
one straight-chord shade; professional = real-ratio conical berry, many small seeds, pointed sepals, hard shade
band + white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="strawberry", name="strawberry", emoji="1F353", group="food_drink", subgroup="food-fruit",
            tags=["strawberry", "berry", "fruit", "food", "red", "sweet", "summer"], kind="food",
            template="object_rigid", drawn="side", main="berry", tier=1)

SKELETON = {"body": (None, 0, "body"), "cap_back": ("body", -1, None), "prop": ("body", 1, "prop"),
            "cap": ("body", 2, None)}

PROPS = {
    "rounded": {"W": 53, "H": 110, "top": 0.6, "us": 0.22, "k": 1.6, "L": 34, "stem": 24, "stem_w": 11,
                "size": {"h": 5.0, "w": 3.8}},
    "simple": {"W": 53, "H": 110, "top": 0.6, "us": 0.22, "k": 1.7, "L": 34, "stem": 26, "stem_w": 9,
               "size": {"h": 5.0, "w": 3.6}},
    "professional": {"W": 47, "H": 114, "top": 0.58, "us": 0.2, "k": 1.45, "L": 32, "stem": 24, "stem_w": 6,
                     "size": {"h": 5.0, "w": 3.3}},
}


def half_w(P, u):
    """Half width of the berry at u (0 = top, 1 = tip)."""
    W, a, us = P["W"], P["top"], P["us"]
    if u <= us:
        return W * (a + (1 - a) * math.sin(math.pi / 2 * u / us))
    v = (u - us) / (1 - us)
    return W * max(0.0, 1 - v ** P["k"]) ** 0.5


def outline_pts(P, n=18, dome=5.0):
    """Closed berry outline, clockwise from the top centre: the domed top, the right side down to the tip, the
    left side back up."""
    H = P["H"]
    us = [(i / n) ** 0.85 for i in range(n + 1)]
    right = [(half_w(P, u), -H * (1 - u)) for u in us[:-1]]
    a = P["top"] * P["W"]
    top = [(a * math.sin(math.pi / 2 * t), -H - dome * math.cos(math.pi / 2 * t)) for t in (0.0, 0.35, 0.7)]
    left = [(-x, y) for x, y in reversed(right)]
    return top + right + [(0.0, 0.0)] + left + [(-x, y) for x, y in reversed(top[1:])]


def joints(P):
    H = P["H"]
    return {"body": (0, 0), "cap_back": (0, -H - 2), "prop": (1, -H - 4), "cap": (0, -H - 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def sepals(P, J, dirs, sy=0.55, base=9.0, width=0.3, full=0.45):
    """A fan of sepals round the cap centre: (direction degrees, length share) per sepal, directions rising
    (0 = right, 90 = down; y squashed by sy: the ruff seen from the side). Each sepal = shoulder, tip, shoulder
    (shoulders ``full`` of the way out, spread ``width`` of the gap to the neighbour); valleys at the base radius
    between them; the fan closes with a dome over the far side of the cap centre."""
    cx, cy = J["cap"]
    L = P["L"]

    def at(deg, rad):
        a = math.radians(deg)
        return (cx + rad * math.cos(a), cy + rad * math.sin(a) * sy)
    ds = [d for d, _ in dirs]
    gaps = [ds[i + 1] - ds[i] for i in range(len(ds) - 1)]
    gaps = [gaps[0]] + gaps + [gaps[-1]]
    pts = [at(ds[0] - gaps[0] * 0.5, base)]
    for i, (d, k) in enumerate(dirs):
        g0, g1 = gaps[i], gaps[i + 1]
        if full:
            pts.append(at(d - g0 * width, base + L * k * full))
        pts.append(at(d, L * k))
        if full:
            pts.append(at(d + g1 * width, base + L * k * full))
        pts.append(at(d + g1 * 0.5, base))
    a0, a1 = ds[-1] + gaps[-1] * 0.5, ds[0] - gaps[0] * 0.5 + 360
    for j in range(1, 6):
        pts.append(at(a0 + (a1 - a0) * j / 6, base))
    return pts


def stem(P, J, bend=0.28):
    """Tapered stem quad from the cap centre, leaning right."""
    sx, sy = J["prop"]
    L, sw = P["stem"], P["stem_w"]
    tip = (sx + L * bend, sy - L)
    return [(sx - sw / 2, sy + 6), (sx + sw / 2, sy + 6), (tip[0] + sw * 0.32, tip[1]), (tip[0] - sw * 0.32, tip[1])]


def seed_spots(P, rows, margin):
    """Seed centres in staggered rows (u along the berry, s across), kept margin px inside the outline."""
    H = P["H"]
    out = []
    for u, ss in rows:
        hw = half_w(P, u)
        for s in ss:
            x = s * hw
            if abs(x) <= hw - margin:
                out.append((x, -H * (1 - u), s))
    return out


def band(pts, i0, i1, c, k):
    """A crescent hugging the outline from point i0 to i1: the rim, then back pulled towards c by (1 - k) at the
    middle, tapering to nothing at both ends."""
    rim = [pts[i % len(pts)] for i in range(i0, i1 + 1)]
    n = len(rim) - 1
    inner = []
    for j, (x, y) in enumerate(rim):
        t = math.sin(math.pi * j / n)
        inner.append((x + (c[0] - x) * (1 - k) * t, y + (c[1] - y) * (1 - k) * t))
    return rim + list(reversed(inner[1:-1]))


def inset(pts, d):
    """Pull every point d px towards the centroid (keeps shade fills inside the ink)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for x, y in pts:
        dx, dy = cx - x, cy - y
        m = math.hypot(dx, dy) or 1
        out.append((x + dx / m * d, y + dy / m * d))
    return out


NEAR = [(8, 1.0), (50, 0.95), (90, 0.8), (130, 0.95), (172, 1.0)]
FAR = [(-150, 0.8), (-105, 0.7), (-70, 0.75), (-28, 0.8)]


def draw_rounded(r, J, P):
    W, H = P["W"], P["H"]
    pts = outline_pts(P)
    part(r, J, "body").poly(pts, "$berry", smooth=True)
    r.poly(band(inset(pts, 3), 6, 19, (-W * 0.3, -H * 0.62), 0.74), "$berry.shade", smooth=True, stroke="none")
    rows = [(0.4, (-0.55, 0.05, 0.6)), (0.62, (-0.3, 0.35)), (0.82, (0.02,))]
    for x, y, s in seed_spots(P, rows, 9):
        r.ellipse(x, y, 3.0, 4.6, "$seed", rotate=s * 25, stroke="none")
    part(r, J, "cap_back").poly(sepals(P, J, FAR, sy=0.8, base=9, width=0.34, full=0.5), "$leaf.shade",
                                smooth=True)
    sx, sy = J["prop"]
    part(r, J, "prop").capsule((sx, sy + 4), (sx + P["stem"] * 0.28, sy - P["stem"]), P["stem_w"] / 2,
                               P["stem_w"] * 0.38, "$leaf")
    part(r, J, "cap").poly(sepals(P, J, NEAR, base=12, width=0.34, full=0.55), "$leaf", smooth=True)


def facets(P):
    """Corners of the faceted berry: flat top, three straight cuts down each side, a short flat tip."""
    W, H, a = P["W"], P["H"], P["top"]
    us = (0.0, 0.2, 0.48, 0.74, 0.93)
    right = [(a * W, -H)] + [(half_w(P, u), -H * (1 - u)) for u in us[1:]]
    right[-1] = (W * 0.16, -H * 0.04)
    tip = [(W * 0.05, 0.0), (-W * 0.05, 0.0)]
    left = [(-x, y) for x, y in reversed(right)]
    return right + tip + left


def diamond(x, y, w, h, lean=0.0):
    c, s = math.cos(lean), math.sin(lean)

    def p(dx, dy):
        return (x + dx * c - dy * s, y + dx * s + dy * c)
    return [p(0, -h), p(w, 0), p(0, h), p(-w, 0)]


def draw_simple(r, J, P):
    W, H = P["W"], P["H"]
    body = facets(P)
    part(r, J, "body").poly(body, "$berry")
    lit, dark = chord_split(inset(body, 2.5), (-W * 0.35, -2), (W * 1.1, -H * 0.82), least=6)
    if dark:
        r.poly(dark, "$berry.shade", stroke="none")
    rows = [(0.4, (-0.55, 0.05, 0.6)), (0.62, (-0.32, 0.35)), (0.82, (0.02,))]
    for x, y, s in seed_spots(P, rows, 9):
        r.poly(diamond(x, y, 3.2, 5.0, math.radians(s * 25)), "$seed", stroke="none")
    part(r, J, "cap_back").poly(sepals(P, J, FAR, sy=0.8, base=8, width=0.22, full=0.4), "$leaf.shade")
    part(r, J, "prop").poly(stem(P, J), "$leaf")
    part(r, J, "cap").poly(sepals(P, J, NEAR, base=11, width=0.24, full=0.4), "$leaf")


def draw_professional(r, J, P):
    W, H = P["W"], P["H"]
    pts = outline_pts(P, n=24, dome=4.0)
    part(r, J, "body").poly(pts, "$berry", smooth=True)
    r.poly(band(inset(pts, 1.5), 6, 25, (-W * 0.35, -H * 0.6), 0.72), "$berry.shade", smooth=True, stroke="none")
    rows = [(0.3, (-0.75, -0.25, 0.25, 0.72)), (0.46, (-0.55, 0.0, 0.52)), (0.6, (-0.72, -0.26, 0.24, 0.7)),
            (0.74, (-0.45, 0.02, 0.47)), (0.87, (-0.2, 0.25))]
    for x, y, s in seed_spots(P, rows, 5):
        fill = "$seed.shade" if s > 0.4 or y > -H * 0.2 else "$seed"
        r.ellipse(x, y, 1.9, 3.1, fill, rotate=s * 28, stroke="none")
    r.ellipse(-W * 0.55, -H * 0.68, 3.0, 10.0, "#ffffff", rotate=24, stroke="none")
    part(r, J, "cap_back").poly(sepals(P, J, FAR, sy=0.8, base=7, width=0.2, full=0.5), "$leaf.shade",
                                smooth=True)
    part(r, J, "prop").poly(stem(P, J), "$leaf")
    part(r, J, "cap").poly(sepals(P, J, NEAR, base=9, width=0.2, full=0.5), "$leaf", smooth=True)


COLOURS = {
    "rounded": {"berry": "#e8443a", "seed": "#ffe27a", "leaf": "#5cc46a", "line": "#5d1b17"},
    "simple": {"berry": "#e8443a", "seed": "#ffd23f", "leaf": "#5cc46a", "line": "#94261f"},
    "professional": {"berry": "#c94a3f", "seed": "#efd27a", "leaf": "#4e9a58", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "plump soft heart-cone with bean seeds and a soft leafy ruff",
        "simple": "faceted cone with diamond seeds and kite-shaped sepals",
        "professional": "real-ratio conical berry with small seeds, pointed sepals and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Strawberry", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} strawberry, side view, tip down: {LOOK[style]}; "
                             "green cap with a short stem (sways).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "strawberry"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"strawberry-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
