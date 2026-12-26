#!/usr/bin/env python3
""""cheese wedge" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the wedge's centre, base on y 0), the same in every style;
- ``PROPS``: per style the wedge frame (half length, thick-end height, depth offset) and the holes;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the cheddar colour variant.

    python scripts/dev/assets/items/cheese_wedge.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/cheese_wedge.py --style simple --save

A wedge lying on its base, tip pointing right, seen a little from above and from the thick end: the front
triangle (holes), the sloped top face (lighter, holes) and the rind on the thick end (left). Rounded = one soft
hull with the faces laid on, round holes, flat; simple = crisp cut-card faces, faceted holes, one straight-chord
shade on the front; professional = real-ratio slab with thin colour edges, lit top face, holes with a lit inner
wall.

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

META = dict(id="cheese_wedge", name="cheese wedge", emoji="1F9C0", group="food_drink", subgroup="food-prepared",
            tags=["cheese", "cheese wedge", "food", "dairy", "swiss cheese", "snack"], kind="food",
            template="object_rigid", drawn="side", main="cheese", tier=1, aliases=["cheese", "wedge of cheese"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"L": 76, "H": 92, "d": (24, 28), "fil": 13,
                "front": [(0.2, 0.42, 0.15), (0.5, 0.17, 0.1), (0.13, 0.12, 0.07)],
                "top": [(0.28, 0.5, 0.11), (0.62, 0.5, 0.08)], "size": {"h": 7.5, "w": 11}},
    "simple": {"L": 80, "H": 84, "d": (24, 24), "fil": 3,
               "front": [(0.2, 0.42, 0.15), (0.4, 0.19, 0.095), (0.12, 0.12, 0.075)],
               "top": [(0.3, 0.5, 0.11), (0.64, 0.5, 0.08)], "size": {"h": 7, "w": 11.5}},
    "professional": {"L": 92, "H": 74, "d": (26, 20), "fil": 2,
                     "front": [(0.22, 0.4, 0.15), (0.52, 0.17, 0.1), (0.1, 0.12, 0.08), (0.34, 0.14, 0.055)],
                     "top": [(0.26, 0.5, 0.12), (0.6, 0.45, 0.085)], "size": {"h": 6.5, "w": 13}},
}


def frame(P):
    """Corner points of the wedge (x centred on the drawn box): front triangle, top face, rind end, silhouette."""
    L, H = P["L"], P["H"]
    dx, dy = P["d"]
    sx = dx / 2.0
    a = (-L + sx, 0.0)
    tip = (L + sx, 0.0)
    top = (-L + sx, -H)
    tip_b = (tip[0] - dx, -dy)
    top_b = (top[0] - dx, top[1] - dy)
    a_b = (a[0] - dx, -dy)
    return {"a": a, "tip": tip, "top": top, "tip_b": tip_b, "top_b": top_b, "a_b": a_b,
            "front": [a, tip, top], "upper": [top, tip, tip_b, top_b], "rind": [a, top, top_b, a_b],
            "sil": [a, tip, tip_b, top_b, a_b]}


def joints(P):
    return {"body": (0, -round(P["H"] / 2.0, 1))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def fillet(points, rad, n=5):
    """A closed polygon with each corner rounded (radius-ish ``rad``, at most 0.45 of either edge)."""
    out = []
    m = len(points)
    for i in range(m):
        p0, p1, p2 = points[i - 1], points[i], points[(i + 1) % m]
        e1 = (p0[0] - p1[0], p0[1] - p1[1])
        e2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*e1), math.hypot(*e2)
        t = min(rad, 0.45 * l1, 0.45 * l2)
        q1 = (p1[0] + e1[0] / l1 * t, p1[1] + e1[1] / l1 * t)
        q2 = (p1[0] + e2[0] / l2 * t, p1[1] + e2[1] / l2 * t)
        for k in range(n + 1):
            u = k / n
            out.append((round((1 - u) ** 2 * q1[0] + 2 * u * (1 - u) * p1[0] + u * u * q2[0], 2),
                        round((1 - u) ** 2 * q1[1] + 2 * u * (1 - u) * p1[1] + u * u * q2[1], 2)))
    return out


def even(points, step=6.0):
    """The closed polygon resampled at about ``step`` px (smooth polys need evenly spaced points)."""
    out = []
    m = len(points)
    for i in range(m):
        p, q = points[i], points[(i + 1) % m]
        n = max(1, int(round(math.hypot(q[0] - p[0], q[1] - p[1]) / step)))
        out += [(round(p[0] + (q[0] - p[0]) * k / n, 2), round(p[1] + (q[1] - p[1]) * k / n, 2)) for k in range(n)]
    dedup = [out[0]]
    for pt in out[1:]:
        if math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > 2.0:
            dedup.append(pt)
    return dedup


def clip(subject, hull):
    """Sutherland-Hodgman: ``subject`` clipped to the convex polygon ``hull`` (either winding)."""
    area = sum(hull[i - 1][0] * hull[i][1] - hull[i][0] * hull[i - 1][1] for i in range(len(hull)))
    sgn = 1 if area > 0 else -1
    out = list(subject)
    for i in range(len(hull)):
        a, b = hull[i - 1], hull[i]

        def inside(p):
            return sgn * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) >= 0

        def cut(p, q):
            sp = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
            sq = (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])
            t = sp / (sp - sq) if sp != sq else 0.0
            return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
        src, out = out, []
        for j, q in enumerate(src):
            p = src[j - 1]
            if inside(q):
                if not inside(p):
                    out.append(cut(p, q))
                out.append(q)
            elif inside(p):
                out.append(cut(p, q))
    return [(round(x, 2), round(y, 2)) for x, y in out]


def front_hole(F, P, u, v):
    a, tip, top = F["a"], F["tip"], F["top"]
    return (a[0] + u * (tip[0] - a[0]), a[1] + v * (top[1] - a[1]))


def top_hole(F, P, s, t):
    """Centre of a hole on the top face and the slope angle (degrees)."""
    top, tip = F["top"], F["tip"]
    dx, dy = P["d"]
    x = top[0] + s * (tip[0] - top[0]) - t * dx
    y = top[1] + s * (tip[1] - top[1]) - t * dy
    return (x, y), math.degrees(math.atan2(tip[1] - top[1], tip[0] - top[0]))


def ngon(cx, cy, rx, ry, n, rot=0.0):
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    pts = []
    for i in range(n):
        a = math.radians(360.0 * i / n + 180.0 / n)
        ex, ey = rx * math.cos(a), ry * math.sin(a)
        pts.append((round(cx + ex * c - ey * s, 2), round(cy + ex * s + ey * c, 2)))
    return pts


def tilt(P):
    """How squashed the top face is (its depth over its slope length): top-face holes get that ry / rx."""
    dx, dy = P["d"]
    return max(0.38, min(0.6, math.hypot(dx, dy) / (P["H"] * 0.9)))


def draw_rounded(r, J, P):
    F = frame(P)
    hull = fillet(F["sil"], P["fil"], 6)
    inner = fillet(F["sil"], P["fil"] - 1, 6)
    part(r, J, "body")
    r.poly(even(hull), "$rind", smooth=True)
    r.poly(clip(F["upper"], inner), "$top", stroke="none")
    r.poly(clip(F["front"], inner), "$cheese", stroke="none")
    H = P["H"]
    for u, v, k in P["front"]:
        cx, cy = front_hole(F, P, u, v)
        r.ellipse(cx, cy, k * H, k * H * 0.92, "$cheese.shade", stroke="none")
    for s, t, k in P["top"]:
        (cx, cy), ang = top_hole(F, P, s, t)
        r.ellipse(cx, cy, k * H, k * H * tilt(P), "$cheese.shade", rotate=ang, stroke="none")


def draw_simple(r, J, P):
    F = frame(P)
    hull = fillet(F["sil"], P["fil"], 2)
    part(r, J, "body")
    r.poly(hull, "$rind")
    r.poly(clip(F["upper"], hull), "$top", stroke="none")
    front = clip(F["front"], hull)
    a, tip, top = F["a"], F["tip"], F["top"]
    c0 = (a[0] + 0.4 * (tip[0] - a[0]), 1.0)
    c1 = (top[0] + 0.7 * (tip[0] - top[0]), top[1] + 0.7 * (tip[1] - top[1]) - 1)
    lit, dark = chord_split(front, c0, c1, least=6)
    if not lit:
        lit, dark = front, []
    r.poly(front, "$cheese", stroke="none")
    if dark:
        r.poly(dark, "$cheese.shade", stroke="none")
    H = P["H"]
    for u, v, k in P["front"]:
        cx, cy = front_hole(F, P, u, v)
        r.poly(ngon(cx, cy, k * H, k * H * 0.92, 8), "$cheese.shade", stroke="none")
    for s, t, k in P["top"]:
        (cx, cy), ang = top_hole(F, P, s, t)
        r.poly(ngon(cx, cy, k * H, k * H * tilt(P), 8, ang), "$cheese.shade", stroke="none")


def draw_professional(r, J, P):
    F = frame(P)
    hull = fillet(F["sil"], P["fil"], 2)
    part(r, J, "body")
    r.poly(hull, "$cheese")
    r.poly(clip(F["rind"], hull), "$rind")
    r.poly(clip(F["upper"], hull), "$cheese.light")
    a, tip = F["a"], F["tip"]
    strip = [(a[0] + 1, -0.5), (tip[0] - 14, -0.5), (tip[0] - 26, -5.5), (a[0] + 1, -5.5)]
    r.poly(clip(strip, hull), "$cheese.shade", stroke="none")
    H = P["H"]
    for u, v, k in P["front"]:
        cx, cy = front_hole(F, P, u, v)
        rx, ry = k * H, k * H * 0.9
        r.ellipse(cx, cy, rx, ry, "$cheese.shade", stroke="none")
        r.poly(crescent(cx, cy, rx - 0.5, ry - 0.5, -10, 120, max(1.6, rx * 0.3)), "$cheese", smooth=True,
               stroke="none")
    for s, t, k in P["top"]:
        (cx, cy), ang = top_hole(F, P, s, t)
        rx, ry = k * H, k * H * tilt(P)
        r.ellipse(cx, cy, rx, ry, "$cheese.shade", rotate=ang, stroke="none")
        r.poly(crescent(cx, cy, rx - 0.5, ry - 0.5, 10, 150, max(1.4, ry * 0.35), rotate=ang), "$cheese",
               smooth=True, stroke="none")


COLOURS = {
    "rounded": {"cheese": "#ffd23f", "top": "#ffe680", "rind": "#f0b040", "line": "#5c4508"},
    "simple": {"cheese": "#ffd23f", "top": "#ffe27a", "rind": "#f0a830", "line": "#94700f"},
    "professional": {"cheese": "#e2b843", "rind": "#cf8f38", "line": "#5d4a1b"},
}
CHEDDAR = {
    "rounded": {"cheese": "#ff9a2e", "top": "#ffbd6b", "rind": "#e8702a", "line": "#5a2c08"},
    "simple": {"cheese": "#ff9a2e", "top": "#ffb45e", "rind": "#e8792a", "line": "#99520f"},
    "professional": {"cheese": "#d9843a", "rind": "#b8642c", "line": "#57341a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft chunky hull with round holes", "simple": "crisp cut-card faces with faceted holes and "
        "a straight-chord shade", "professional": "real-ratio slab with a lit top face, a rind edge and holes with "
        "a lit inner wall"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cheese wedge", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "cheddar", colours=CHEDDAR[style])
    r.data["description"] = (f"{style.capitalize()} wedge of holey yellow cheese lying on its base, tip to the "
                             f"right, rind on the thick end: {LOOK[style]}; colour variant cheddar (orange).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2b",
                                                  "cheese_wedge"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cheese_wedge-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
