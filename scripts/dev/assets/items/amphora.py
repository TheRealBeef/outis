#!/usr/bin/env python3
"""Amphora in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: two handles, foot, painted belly, neck, lip), rim (a drawing-less spot at the opening, for
  flowers or whatever is put in) and spill (state-only wine: the run from the lip and its pool on the ground);
- ``PROPS``: proportions per style (the outline as [y, half width], handles, painted bands);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view, states (upright, tipped, spilled) + the black variant.

    python scripts/dev/assets/items/amphora.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/amphora.py --style simple --save

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, _shape_pts, band, clip, convex, even, in_px, shade_split, soft,  # noqa: E402
                        spline, split_pieces, thick)

META = dict(id="amphora", name="amphora", emoji="1F3FA", group="food_drink", subgroup="dishware",
            tags=["amphora", "vase", "jar", "urn", "pottery", "ancient", "Greek", "Roman", "wine", "oil"],
            kind="object", template="object_rigid", drawn="side", main="clay", tier=2,
            aliases=["Greek vase", "clay jar", "ancient jug"], size_cm={"h": 50, "w": 30})

SKELETON = {"body": (None, 0, "body"), "rim": ("body", 1, None), "spill": ("body", -2, None)}

# belly: shoulder to foot; neck: [top y, base y, half width top, base]; lip / foot: [y0, y1, half widths];
# handle: right centre line from the neck to the shoulder; bands: painted stripes [y0, y1]
PROPS = {
    "rounded": {"belly": [(-110, 14), (-102, 34), (-86, 49), (-66, 51), (-44, 40), (-24, 24), (-10, 15)],
                "neck": (-156, -98, 13, 15), "lip": (-168, -152, 24), "foot": (-13, 0, 20, 25),
                "handle": [(8, -139), (34, -141), (48, -127), (46, -108), (36, -92)], "hw": 10,
                "bands": [(-80, -54)]},
    "simple": {"belly": [(-116, 17), (-104, 40), (-82, 50), (-62, 46), (-12, 13)],
               "neck": (-156, -110, 13, 15), "lip": (-168, -154, 22), "foot": (-14, 0, 15, 24),
               "handle": [(8, -140), (43, -140), (43, -122), (34, -98)], "hw": 9,
               "bands": [(-87, -58)]},
    "professional": {"belly": [(-122, 13), (-117, 21), (-108, 34), (-95, 43), (-80, 46.5), (-64, 44), (-46, 34.5),
                               (-28, 22), (-14, 12), (-9, 9)],
                     "neck": (-158, -118, 14, 13), "lip": (-168, -158, 21), "foot": (-10, 0, 13, 20),
                     "handle": [(9, -150), (28, -152), (36, -140), (35, -122), (30, -106)], "hw": 7,
                     "bands": [(-96, -92), (-88, -68), (-64, -60)]},
}


def joints(P):
    return {"body": (0.0, -80.0), "rim": (0.0, float(P["lip"][0]))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(pts):
    return [(-x, y) for x, y in pts]


def contour(P, per=6):
    """The belly as a smooth closed outline, flat across its top and bottom."""
    right = spline([(w, y) for y, w in P["belly"]], per=per, closed=False)
    return right + mirror(right[::-1])


def between(shape, y0, y1, x0=-90.0, x1=90.0):
    """The pieces of a shape between two heights (a painted stripe)."""
    return split_pieces(clip(shape, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))


def shrink(pts, d):
    """A symmetric outline pulled in by about d px sideways, so paint and shade stay inside the ink."""
    return [(x - math.copysign(min(abs(x), d), x), y) for x, y in pts]


def width_at(shape, y):
    """Half width of a symmetric outline at height y."""
    best = 0.0
    for (ax, ay), (bx, by) in zip(shape, shape[1:] + shape[:1]):
        if min(ay, by) <= y <= max(ay, by) and ay != by:
            best = max(best, ax + (bx - ax) * (y - ay) / (by - ay))
    return best


def right_shade(shape, y0, y1, depth, inset, n=18):
    """A shade strip hugging the right wall, widest in the middle, tapering to nothing at both ends."""
    ys = [y0 + (y1 - y0) * i / n for i in range(n + 1)]
    outer = [(width_at(shape, y) - inset, y) for y in ys]
    inner = [(x - depth * math.sin(math.pi * i / n) ** 0.7, y) for i, (x, y) in enumerate(outer)]
    return outer + inner[1:-1][::-1]


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)),
             cy + ry * math.sin(math.radians(rot + 360.0 * i / n))) for i in range(n)]


def handles(r, P, smooth, soft_ends=False):
    line = spline(P["handle"], per=8, closed=False) if smooth else P["handle"]
    pts = thick(line, P["hw"], join="round" if smooth else "mitre", cap="butt")
    if soft_ends:
        pts = even(pts, 4)
    r.poly(pts, "$clay", smooth=soft_ends)
    r.poly(mirror(pts), "$clay", smooth=soft_ends)


def draw_rounded(r, J, P):
    part(r, J, "body")
    belly = contour(P)
    r.poly(even(belly, 5), "$clay", smooth=True)
    handles(r, P, True, soft_ends=True)
    y0, y1, w0, w1 = P["foot"]
    r.poly(soft([(-w0, y0), (w0, y0), (w1, y1), (-w1, y1)], 6, 26), "$glaze", smooth=True)
    n0, n1, a, b = P["neck"]
    r.poly(soft([(-a, n0), (a, n0), (b, n1), (-b, n1)], 4, 30), "$clay", smooth=True)
    r.poly(even(belly, 5), "$clay", smooth=True, stroke="none")
    paint = shrink(belly, 3)
    for y0, y1 in P["bands"]:
        for pc in between(paint, y0, y1):
            r.poly(pc, "$glaze", stroke="none")
    mid = sum(P["bands"][0]) / 2
    for x in (-32, -11, 11, 32):
        r.circle(x, mid, 6.2, "$clay", stroke="none")
    r.poly(right_shade(belly, -51, -16, 13, 4), "$clay.shade", smooth=True, stroke="none")
    t0, t1, w = P["lip"]
    r.rrect(-w, t0, 2 * w, t1 - t0, 7.5, "$glaze")


def draw_simple(r, J, P):
    part(r, J, "body")
    handles(r, P, False)
    y0, y1, w0, w1 = P["foot"]
    foot = [(-w0, y0), (w0, y0), (w1, y1), (-w1, y1)]
    r.poly(foot, "$glaze")
    n0, n1, a, b = P["neck"]
    neck = [(-a, n0), (a, n0), (b, n1), (-b, n1)]
    r.poly(neck, "$clay")
    belly = band(P["belly"])
    r.poly(belly, "$clay")
    cut = ((-6, 0), (54, -100))
    _, dark = shade_split(belly, *cut, least=5)
    if dark:
        r.poly(dark, "$clay.shade", stroke="none")
    paint = shrink(belly, 1.5)
    for y0, y1 in P["bands"]:
        for pc in between(paint, y0, y1):
            lit, dark = shade_split(pc, *cut, least=5)
            r.poly(lit, "$glaze", stroke="none")
            if dark:
                r.poly(dark, "$glaze.shade", stroke="none")
    y0, y1 = P["bands"][0]
    for x in (-28.5, -9.5, 9.5, 28.5):
        r.poly([(x - 7.5, y1 - 7), (x, y0 + 7), (x + 7.5, y1 - 7)], "$clay" if x < 20 else "$clay.shade", stroke="none")
    t0, t1, w = P["lip"]
    r.poly([(-w, t0), (w, t0), (w - 4, t1), (-w + 4, t1)], "$glaze")


def meander(x0, y0, w, h, t):
    """One Greek key: a square hook standing on the band's base line, one closed outline."""
    return thick([(x0, y0 + h), (x0, y0), (x0 + w, y0), (x0 + w, y0 + h * 0.62), (x0 + w * 0.5, y0 + h * 0.62)],
                 t, join="mitre", cap="butt")


def draw_professional(r, J, P):
    part(r, J, "body")
    handles(r, P, True)
    y0, y1, w0, w1 = P["foot"]
    r.poly([(-w0 + 3, y0), (w0 - 3, y0), (w0, y0 + 4), (w1, y1 - 3), (w1, y1), (-w1, y1), (-w1, y1 - 3), (-w0, y0 + 4)],
           "$glaze")
    n0, n1, a, b = P["neck"]
    right = spline([(a, n0), (b - 1.5, (n0 + n1) / 2), (b, n1 - 2), (P["belly"][1][1], P["belly"][1][0])], per=6,
                   closed=False)
    lower = [q for q in spline([(w, y) for y, w in P["belly"]], per=6, closed=False) if q[1] > right[-1][1] + 0.5]
    side = right + lower
    pot = side + mirror(side[::-1])
    r.poly(pot, "$clay")
    r.poly(right_shade(pot, -114, -11, 13, 0.9, 26), "$clay.shade", stroke="none")
    r.poly([(a * 0.35, n0 + 1), (a - 1, n0 + 1), (b - 2.2, (n0 + n1) / 2), (b - 0.6, n1 + 1), (b * 0.35, n1 - 2)],
           "$clay.shade", stroke="none")
    paint = shrink(pot, 0.8)
    for y0, y1 in P["bands"]:
        for pc in between(paint, y0, y1):
            r.poly(pc, "$glaze", stroke="none")
    y0, y1 = P["bands"][1]
    for i in range(5):
        r.poly(meander(-36 + i * 15.5, y0 + 5, 10, y1 - y0 - 8.5, 2.6), "$clay", stroke="none")
    for i in range(-2, 3):
        x = i * 7.2
        r.poly([(x * 0.5 - 1.7, -13), (x * 0.5 + 1.7, -13), (x * 1.55, -35)], "$glaze", stroke="none")
    gx = [(-width_at(pot, y) + 7, y) for y in (-109, -105, -101, -98)]
    r.poly(thick(spline(gx, per=4, closed=False), 4), "$clay.light", stroke="none")
    t0, t1, w = P["lip"]
    r.poly([(-w + 2, t0), (w - 2, t0), (w, t0 + 2), (w - 1, t0 + 6), (a + 1, t1 + 1), (-a - 1, t1 + 1),
            (-w + 1, t0 + 6), (-w, t0 + 2)], "$glaze")


def solid(r):
    return [q for p in r.data["parts"] if p["id"] == "body" for q in _shape_pts(p.get("shapes") or [])]


def turn(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return (c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a))


def lying(r, J):
    """The turn (clockwise, mouth to the right) and drop at which the jar rests on its side: the hull edge under the
    belly's centre lies flat on the ground."""
    hull, c = convex(solid(r)), J["body"]
    best = None
    for (ax, ay), (bx, by) in zip(hull, hull[1:] + hull[:1]):
        if min(ax, bx) > 5 and min(ay, by) <= c[1] <= max(ay, by):
            best = 90.0 + math.degrees(math.atan2((bx - ax) * math.copysign(1, by - ay), abs(by - ay)))
    best = 90.0 if best is None else best
    return round(best, 2), round(-max(turn(q, c, best)[1] for q in hull), 2)


def draw_spill(r, J, P, style, deg, lift):
    """The wine from the lying jar's lip down to the ground and out into a pool, drawn level about its spot on the
    ground (the state turns it back and moves it there). Returns that spot in the upright jar's frame."""
    w = P["lip"][2]
    lx, ly = turn((w - 7, P["lip"][0]), J["body"], deg)
    ly += lift
    r.part("spill", [lx, 0], parent="body", z=SKELETON["spill"][1])
    r.draw("pool")
    t, h = {"rounded": (11, 11), "simple": (10, 10), "professional": (7, 7)}[style]
    x0, x1 = lx - 12, lx + 66
    if style == "simple":
        r.poly([(lx - 10, ly - 3), (lx + 3, ly - 3), (lx + t, ly + 8), (lx + t + 8, -h), (x1 - 12, -h), (x1, -3),
                (x1, 0), (x0, 0), (x0, -5), (lx - 1, -h)], "$wine")
    else:
        top = [(lx - 10, ly - 4), (lx + 2, ly - 4), (lx + t, ly + 6), (lx + t + 4, -h - 3), (lx + t + 16, -h),
               (x1 - 12, 1 - h), (x1, -h * 0.35), (x1 - 5, 0), (x0 + 3, 0), (x0, -h * 0.4), (lx - 2, -h)]
        r.poly(soft(top, 6 if style == "rounded" else 4, 44), "$wine", smooth=True)
    if style == "professional":
        r.poly(thick([(lx + 24, 2.6 - h), (lx + 44, 2.9 - h)], 2.2), "$wine.light", stroke="none")
    at = turn((lx, -lift), J["body"], -deg)
    return at[0] - lx, at[1]


COLOURS = {
    "rounded": {"clay": "#f07a35", "glaze": "#7a4030", "wine": "#b5304a", "line": "#5a2410"},
    "simple": {"clay": "#ee8440", "glaze": "#7a4534", "wine": "#b5304a", "line": "#924513"},
    "professional": {"clay": "#cf7a46", "glaze": "#5f3d33", "wine": "#8e2c40", "line": "#54301c"},
}
BLACK = {
    "rounded": {"clay": "#5f5753", "glaze": "#f07a35"},
    "simple": {"clay": "#645b57", "glaze": "#ee8440"},
    "professional": {"clay": "#57504d", "glaze": "#cf7a46"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky round-bellied jar with a dotted band",
        "simple": "straight cut-card sides, squared handles and a band of triangles",
        "professional": "a slender Greek jar with a key-pattern band, rays above the foot and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Amphora", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    part(r, J, "rim")
    deg, lift = lying(r, J)
    dx, dy = draw_spill(r, J, P, style, deg, lift)
    r.asset(style=style, **META)
    r.view("side", {})
    down = {"rotate": deg, "y": in_px(lift)}
    # the pool grows out of nothing once the mouth is low
    none = {"swap": "plain", "scale_x": 0.05, "scale_y": 0.05}
    pool = {"rotate": -deg, "x": in_px(dx), "y": in_px(dy)}
    r.state("upright", {"body": {"rotate": 0, "y": 0}, "spill": {**pool, **none}})
    r.state("tipped", {"body": down, "spill": {**pool, **none}})
    r.state("spilled", {"body": down, "spill": {**pool, "swap": "pool", "scale_x": 1, "scale_y": 1,
                                                                "delay": 0.85}})
    r.variant("colour", "black", colours=BLACK[style])
    r.data["description"] = (f"{style.capitalize()} terracotta amphora with two handles, a narrow neck and dark painted "
                             f"bands, side view: {LOOK[style]}. States upright, tipped (lying on its side, mouth to "
                             f"the right) and spilled (lying, red wine running out into a pool); colour variant black "
                             f"(black jar, orange paint). Part rim = the spot at the opening (flowers, a cork).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "amphora"),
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
        sheet.save(os.path.join(a.out, f"amphora-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
