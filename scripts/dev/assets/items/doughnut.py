#!/usr/bin/env python3
""""doughnut" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the ring's centre), the same in every style (one piece: nothing moves);
- ``PROPS``: per style the ring (top ellipse, side height), the hole, the icing and its drips;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the chocolate / glazed colour variants.

    python scripts/dev/assets/items/doughnut.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/doughnut.py --style simple --save

A ring doughnut lying flat, seen a little from above: dough ring (top face + side band), pink icing over the top
dripping down the front, sprinkles, and a real hole (the far inner wall shows at its top, the page through its
lower part). Rounded = a puffy toy ring, soft scallop drips, chunky pill sprinkles, flat with one soft shade
crescent low right; simple = a cut-card 12-sided ring, straight zigzag drips, square-cut sprinkles, straight-chord
shade; professional = a real-ratio flatter ring, a pale fry band round the side, smooth drips, fine sprinkles,
hard shade + white gloss streak on the icing.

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

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="doughnut", name="doughnut", emoji="1F369", group="food_drink", subgroup="food-sweet",
            tags=["doughnut", "donut", "sweet", "snack", "dessert", "pastry", "icing", "sprinkles", "treat"],
            kind="food", template="object_rigid", drawn="side", main="dough", tier=1, aliases=["donut"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"Rx": 80, "Ry": 46, "t": 32, "hx": 27, "hy": 17, "d": 11, "lip": 6, "drip": 0.55, "waves": 5},
    "simple": {"Rx": 80, "Ry": 44, "t": 28, "hx": 26, "hy": 16, "d": 10, "lip": 6, "drip": 0.55, "n": 12},
    "professional": {"Rx": 84, "Ry": 40, "t": 25, "hx": 25, "hy": 13, "d": 8, "lip": 5, "drip": 0.5},
}
for _p in PROPS.values():
    _p["cy"] = -(_p["t"] + _p["Ry"])
    _h, _w = 2 * _p["Ry"] + _p["t"], 2 * _p["Rx"]
    _p["size"] = {"h": round(10.0 * _h / _w, 1), "w": 10.0, "d": 10.0}

COLOURS = {
    "rounded": {"dough": "#f0a848", "icing": "#ff8fa3", "s1": "#3d8bff", "s2": "#ffd23f", "s3": "#fff3dc",
                "s4": "#5cc46a", "line": "#5a3410"},
    "simple": {"dough": "#e8a04e", "icing": "#ff8fa3", "s1": "#3d8bff", "s2": "#ffd23f", "s3": "#fff3dc",
               "line": "#8a5a20"},
    "professional": {"dough": "#cf9f6e", "fry": "#ead2a8", "icing": "#de8a9c", "s1": "#3a7cc4", "s2": "#e2b843",
                     "s3": "#f8efdc", "gloss": "#ffffff", "line": "#553a20"},
}
CHOCOLATE = {
    "rounded": {"icing": "#8a5230"},
    "simple": {"icing": "#8a5230"},
    "professional": {"icing": "#7a4b2e"},
}
GLAZED = {
    "rounded": {"icing": "#ffe2b0", "s1": "#ffe2b0", "s2": "#ffe2b0", "s3": "#ffe2b0", "s4": "#ffe2b0"},
    "simple": {"icing": "#ffe2b0", "s1": "#ffe2b0", "s2": "#ffe2b0", "s3": "#ffe2b0"},
    "professional": {"icing": "#f3dfb8", "s1": "#f3dfb8", "s2": "#f3dfb8", "s3": "#f3dfb8"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    return {"body": (0, P["cy"] + P["t"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def ell(cx, cy, rx, ry, n=48, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)), cy + ry * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def ring_outline(P, n=None, step=6.0):
    """The doughnut's silhouette: the top face's upper half over the bottom rim's lower half joined by short
    vertical sides. n = facets (corners at left / right), else evenly spaced points."""
    Rx, Ry, t, cy = P["Rx"], P["Ry"], P["t"], P["cy"]
    if n:
        top = [p for p in ell(0, cy, Rx, Ry, n) if p[1] <= cy + 1e-6]
        bot = [p for p in ell(0, cy + t, Rx, Ry, n) if p[1] >= cy + t - 1e-6]
        top = sorted(top, key=lambda p: p[0])
        bot = sorted(bot, key=lambda p: -p[0])
        return top + bot
    m = max(24, int(math.pi * (Rx + Ry) / 2 / step))
    top = [(Rx * math.cos(math.radians(180 + 180 * i / m)), cy + Ry * math.sin(math.radians(180 + 180 * i / m)))
           for i in range(m + 1)]
    k = max(1, int(t / step))
    right = [(Rx, cy + t * j / (k + 1)) for j in range(1, k + 1)]
    bot = [(Rx * math.cos(math.radians(180 * i / m)), cy + t + Ry * math.sin(math.radians(180 * i / m)))
           for i in range(m + 1)]
    left = [(-Rx, cy + t - t * j / (k + 1)) for j in range(1, k + 1)]
    return top + right + bot + left


def clip(subject, clipper):
    """Sutherland-Hodgman: subject polygon clipped by a convex clipper (both in the same winding)."""
    def side(a, b, p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    area = sum(clipper[i][0] * clipper[i - 1][1] - clipper[i - 1][0] * clipper[i][1] for i in range(len(clipper)))
    sgn = -1 if area > 0 else 1
    out = list(subject)
    for i in range(len(clipper)):
        a, b = clipper[i - 1], clipper[i]
        inp, out = out, []
        for j in range(len(inp)):
            p, q = inp[j - 1], inp[j]
            sp, sq = sgn * side(a, b, p), sgn * side(a, b, q)
            if sq >= 0:
                if sp < 0:
                    out.append(_cross(p, q, sp, sq))
                out.append(q)
            elif sp >= 0:
                out.append(_cross(p, q, sp, sq))
        if not out:
            return []
    return out


def _cross(p, q, sp, sq):
    t = sp / (sp - sq)
    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)


def cap(poly, yi):
    """The part of a convex polygon above y = yi, ordered left -> over the top -> right (an open polyline)."""
    half = [(-1e4, yi), (1e4, yi), (1e4, -1e4), (-1e4, -1e4)]
    pts = clip(poly, half)

    def ang(p):
        a = math.atan2(p[1] - yi, p[0])
        return a - 2 * math.pi if a > math.pi / 2 else a
    return sorted(pts, key=ang)


def ray_hit(poly, c, a):
    """Where the ray from c at angle a (degrees, 0 = right, 90 = down) leaves the star-convex polygon."""
    dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
    best = None
    for i in range(len(poly)):
        p, q = poly[i - 1], poly[i]
        ex, ey = q[0] - p[0], q[1] - p[1]
        den = dx * ey - dy * ex
        if abs(den) < 1e-9:
            continue
        wx, wy = p[0] - c[0], p[1] - c[1]
        t = (wx * ey - wy * ex) / den
        u = (wx * dy - wy * dx) / den
        if t > 0 and -1e-9 <= u <= 1 + 1e-9 and (best is None or t < best):
            best = t
    return (c[0] + dx * best, c[1] + dy * best)


def arc_of(poly, c, lo, hi):
    """The polygon's boundary from angle lo to hi round c (its corners in between plus the two ray hits)."""
    def rel(p):
        a = math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))
        while a < lo:
            a += 360
        while a >= lo + 360:
            a -= 360
        return a
    mid = sorted((rel(p), p) for p in poly if lo < rel(p) < hi)
    return [ray_hit(poly, c, lo)] + [p for _, p in mid] + [ray_hit(poly, c, hi)]


def band(outer, inner, c, lo, hi, smooth):
    """One closed band between outer and inner from angle lo to hi round c (radial ends, points along them when
    smooth so smoothing makes no knobs)."""
    o = arc_of(outer, c, lo, hi)
    i = list(reversed(arc_of(inner, c, lo, hi)))

    def bridge(p, q):
        if not smooth:
            return []
        k = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / 6))
        return [(p[0] + (q[0] - p[0]) * j / (k + 1), p[1] + (q[1] - p[1]) * j / (k + 1)) for j in range(1, k + 1)]
    pts = o + bridge(o[-1], i[0]) + i + bridge(i[-1], o[0])
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def hole_parts(P, hole):
    """(lens, wall): the see-through lower part of the hole and the far inner wall above it."""
    d = P["d"]
    low = [(x, y + d) for x, y in hole]
    lens = clip(low, hole)
    yi = P["cy"] + d / 2
    wall = cap(hole, yi) + list(reversed(cap(low, yi)))
    return lens, wall


def icing_outline(P, drip_fn, n=None, step=6.0):
    """The icing's outer edge: the top face inset by lip, its front half running down the side by drip_fn(a)
    (a = 0 .. 180 degrees, front = 90)."""
    Ix, Iy, cy = P["Rx"] - P["lip"], P["Ry"] - P["lip"] * 0.75, P["cy"]
    if n:
        angs = [180 + 360.0 * i / n for i in range(n // 2 + 1)]
        front = [15.0 * i for i in range(1, 12)]
        pts = [(Ix * math.cos(math.radians(a)), cy + Iy * math.sin(math.radians(a))) for a in angs]
        pts += [(Ix * math.cos(math.radians(a)), cy + Iy * math.sin(math.radians(a)) + drip_fn(a)) for a in front]
        return pts
    m = max(48, int(math.pi * (Ix + Iy) / step))
    pts = []
    for i in range(m):
        a = 180 + 360.0 * i / m
        y = cy + Iy * math.sin(math.radians(a))
        if math.sin(math.radians(a)) > 0:
            y += drip_fn(a % 360)
        pts.append((Ix * math.cos(math.radians(a)), y))
    return pts


def sprinkle(cx, cy, length, width, ang):
    """A sprinkle as a straight-sided slim quad (simple / professional)."""
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    hl, hw = length / 2, width / 2
    return [(cx + ca * u - sa * v, cy + sa * u + ca * v) for u, v in ((-hl, -hw), (hl, -hw), (hl, hw), (-hl, hw))]


SPRINKLES = [(200, 0.5, 30, "s1"), (235, 0.6, -40, "s2"), (268, 0.45, 80, "s3"), (300, 0.55, 20, "s1"),
             (335, 0.5, -60, "s2"), (20, 0.5, 45, "s3"), (60, 0.45, -20, "s1"), (115, 0.45, 60, "s2"),
             (155, 0.5, -30, "s3")]


SPRINKLES_EXTRA = [(218, 0.75, -10, "s3"), (250, 0.35, 50, "s1"), (285, 0.8, -30, "s2"), (318, 0.3, 70, "s3"),
                   (355, 0.8, 10, "s1"), (40, 0.75, -50, "s2"), (88, 0.75, 15, "s3"), (135, 0.8, -60, "s1"),
                   (178, 0.3, 40, "s2")]


def sprinkle_spots(P, count=None, extra=False):
    Ix, Iy, cy = P["Rx"] - P["lip"], P["Ry"] - P["lip"] * 0.75, P["cy"]
    hx, hy = P["hx"] + 4, P["hy"] + 3
    out = []
    for a, s, tilt, slot in (SPRINKLES_EXTRA if extra else SPRINKLES)[:count]:
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        rx, ry = hx + (Ix - hx) * s, hy + (Iy - hy) * s
        out.append((rx * ca, cy + ry * sa, tilt, slot))
    return out


def draw_rounded(r, J, P):
    cy = P["cy"]
    part(r, J, "body")
    outer = ring_outline(P)
    hole = ell(0, cy, P["hx"], P["hy"], 40)
    lens, wall = hole_parts(P, hole)
    c = (0, cy + P["d"] / 2)
    for lo, hi in ((60, 300), (-120, 120)):
        r.poly(band(outer, lens, c, lo, hi, True), "$dough", smooth=True)
    r.poly(wall, "$dough.shade", smooth=True, stroke="none")
    r.poly(crescent(0, cy + P["t"], P["Rx"] - 4, P["Ry"] - 4, -5, 75, 12), "$dough.shade", smooth=True,
           stroke="none")
    t, k = P["t"] * P["drip"], P["waves"]
    icing = icing_outline(P, lambda a: math.sin(math.radians(a)) ** 0.5 * t
                          * (0.55 + 0.45 * math.cos(math.radians(k * 2 * (a - 90)))))
    ih = ell(0, cy, P["hx"] + 4, P["hy"] + 3, 40)
    for lo, hi in ((60, 300), (-120, 120)):
        r.poly(band(icing, ih, (0, cy), lo, hi, True), "$icing", smooth=True, stroke="none")
    for x, y, tilt, slot in sprinkle_spots(P):
        ca, sa = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
        r.capsule((x - 4.5 * ca, y - 4.5 * sa * 0.7), (x + 4.5 * ca, y + 4.5 * sa * 0.7), 2.6, fill=f"${slot}",
                  stroke="none")


def draw_simple(r, J, P):
    cy, n = P["cy"], P["n"]
    part(r, J, "body")
    outer = ring_outline(P, n=n)
    hole = ell(0, cy, P["hx"], P["hy"], 8)
    lens, wall = hole_parts(P, hole)
    c = (0, cy + P["d"] / 2)
    for lo, hi in ((60, 300), (-120, 120)):
        r.poly(band(outer, lens, c, lo, hi, False), "$dough")
    r.poly(wall, "$dough.shade", stroke="none")
    _, dark = chord_split(outer, (-P["Rx"] * 0.1, 0), (P["Rx"], cy + P["t"] * 0.3), least=6)
    if dark:
        r.poly(dark, "$dough.shade", stroke="none")
    t = P["t"] * P["drip"]
    icing = icing_outline(P, lambda a: t * (1.0 if round(a / 15) % 2 else 0.45), n=n)
    ih = ell(0, cy, P["hx"] + 4, P["hy"] + 3, 8)
    for lo, hi in ((60, 300), (-120, 120)):
        r.poly(band(icing, ih, (0, cy), lo, hi, False), "$icing", stroke="none")
    for lo, hi in ((-120, 120),):
        right = band(icing, ih, (0, cy), lo, hi, False)
        _, idark = chord_split(right, (P["Rx"] * 0.15, cy + P["Ry"] + P["t"]), (P["Rx"], cy - P["Ry"] * 0.1), least=6)
        if idark:
            r.poly(idark, "$icing.shade", stroke="none")
    for x, y, tilt, slot in sprinkle_spots(P):
        r.poly(sprinkle(x, y, 10, 4.2, tilt * 0.7), f"${slot}", stroke="none")


def draw_professional(r, J, P):
    cy = P["cy"]
    part(r, J, "body")
    outer = ring_outline(P, step=4)
    hole = ell(0, cy, P["hx"], P["hy"], 48)
    lens, wall = hole_parts(P, hole)
    c = (0, cy + P["d"] / 2)
    # one C band (overlapping halves would get an inner line): a hairline slit at the top, closed by a patch
    r.poly(band(outer, lens, c, 270.05, 629.95, True), "$dough", smooth=True)
    top_y = cy - P["Ry"]
    r.rrect(-2, top_y + 0.25, 4, (cy + P["d"] - P["hy"]) - top_y - 0.5, 0, "$dough", stroke="none")
    r.poly(wall, "$dough.shade", smooth=True, stroke="none")
    fy = cy + P["t"] * 0.55
    fry = ([(P["Rx"] * math.cos(math.radians(a)), fy + (P["Ry"] - 2) * math.sin(math.radians(a))) for a in range(8, 173, 6)]
           + [(P["Rx"] * math.cos(math.radians(a)), fy + 5 + (P["Ry"] - 2) * math.sin(math.radians(a)))
              for a in range(172, 7, -6)])
    r.poly(fry, "$fry", smooth=True, stroke="none")
    r.poly(crescent(0, cy + P["t"], P["Rx"] - 1.5, P["Ry"] - 1.5, -10, 80, 8), "$dough.shade", smooth=True,
           stroke="none")
    t = P["t"] * P["drip"]
    icing = icing_outline(P, lambda a: math.sin(math.radians(a)) ** 0.6 * t
                          * (0.5 + 0.5 * max(math.cos(math.radians(4.2 * (a - 70))), 0) ** 0.7), step=4)
    ih = ell(0, cy, P["hx"] + 3, P["hy"] + 2.5, 48)
    r.poly(band(icing, ih, (0, cy), 270.05, 629.95, True), "$icing", smooth=True)
    iy0 = cy - P["Ry"] + P["lip"] * 0.75
    r.rrect(-2, iy0 + 0.25, 4, (cy - P["hy"] - 2.5) - iy0 - 0.5, 0, "$icing", stroke="none")
    Ix, Iy = P["Rx"] - P["lip"], P["Ry"] - P["lip"] * 0.75
    r.poly(crescent(0, cy, Ix - 2, Iy - 2, -15, 70, 6), "$icing.shade", smooth=True, stroke="none")
    r.ellipse(-Ix * 0.55, cy - Iy * 0.55, 3.0, 13, "$gloss", rotate=62, stroke="none")
    gx, gy = -Ix * 0.55, cy - Iy * 0.55
    for x, y, tilt, slot in sprinkle_spots(P) + sprinkle_spots(P, extra=True):
        if math.hypot(x - gx, (y - gy) * 1.6) < 20:
            continue
        r.capsule((x - 3.5 * math.cos(math.radians(tilt)), y - 2.5 * math.sin(math.radians(tilt))),
                  (x + 3.5 * math.cos(math.radians(tilt)), y + 2.5 * math.sin(math.radians(tilt))), 1.3,
                  fill=f"${slot}", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "puffy toy ring with soft scallop drips and chunky sprinkles",
        "simple": "cut-card twelve-sided ring with zigzag drips and square-cut sprinkles",
        "professional": "flatter real-ratio ring with a pale fry band, smooth drips, fine sprinkles and a gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Doughnut", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "chocolate", colours=CHOCOLATE[style])
    r.variant("colour", "glazed", colours=GLAZED[style])
    r.data["description"] = (f"{style.capitalize()} ring doughnut lying flat, seen a little from above, pink icing "
                             f"with sprinkles and a real hole: {LOOK[style]}; colour variants chocolate and glazed.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "doughnut"),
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
        sheet.save(os.path.join(a.out, f"doughnut-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
