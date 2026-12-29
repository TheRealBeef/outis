#!/usr/bin/env python3
"""briefs in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the pair laid out face-on, crotch on y 0), the same in every style; one rigid piece;
- ``PROPS``: proportions per style (waist, side, leg opening and crotch points; band and trim widths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants + how it is worn.

    python scripts/dev/assets/items/briefs.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/briefs.py --style simple --save

The briefs: blue cotton, a pale elastic waistband dipping at the front with the inside back showing in the shade tone,
high leg openings with pale binding, an upside-down Y seam on the front. Styles differ by shape language: rounded = a
puffy cushion with a fat overhanging band, flat; simple = straight-cut card with two-facet leg openings and a hard
straight shade; professional = a real-ratio contour with a striped band, a shade side, creases and a light streak.

Rig coords: y down, crotch on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, ribbon, soft, thick  # noqa: E402
from outis_anim import spline as _spline  # noqa: E402

META = dict(id="briefs", name="briefs", emoji="1FA72", group="objects", subgroup="clothing",
            tags=["briefs", "underwear", "underpants", "pants", "swimwear", "clothing", "clothes", "laundry", "wearable"],
            kind="object", template="object_rigid", size_cm={"h": 27, "w": 36, "d": 2}, drawn="front",
            main="cotton", tier=2)

SKELETON = {"body": (None, 0)}

# H height, w waist half width, side (x, y) the leg opening's outer end, leg the opening's inner points, cr crotch
# half width, dip front waist dip, bw waistband, puff band overhang, trim leg binding, seam seam width, fork seam split y
PROPS = {
    "rounded": {"H": 122, "w": 72, "side": (83, -58), "leg": [(56, -47), (37, -27)], "cr": 27,
                "dip": 9, "bw": 24, "puff": 4, "trim": 10, "seam": 4.4, "fork": -52},
    "simple": {"H": 124, "w": 76, "side": (84, -72), "leg": [(43, -38)], "cr": 22,
               "dip": 9, "bw": 21, "puff": 2, "trim": 9, "seam": 4.8, "fork": -56},
    "professional": {"H": 126, "w": 78, "side": (85, -80), "leg": [(60, -62), (39, -38), (26, -14)], "cr": 20,
                     "dip": 8, "bw": 17, "puff": 0, "trim": 6, "seam": 2.5, "fork": -58},
}


def joints(P):
    return {"body": (0.0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def _mirror(pts):
    return [(-x, y) for x, y in pts]


def side_x(P, y):
    """The side seam's x at height y."""
    (x0, y0), (x1, y1) = (P["w"], -P["H"]), P["side"]
    return x0 + (x1 - x0) * (y - y0) / (y1 - y0)


def leg_edge(P, curved):
    """The right leg opening, from the side seam in to the crotch."""
    pts = [P["side"]] + P["leg"] + [(P["cr"], 0)]
    return _spline(pts, per=8, closed=False) if curved else pts


def hull(P, curved):
    half = [(P["w"], -P["H"])] + leg_edge(P, curved)
    return half + _mirror(half)[::-1]


def binding(P, outline, sign):
    """The pale strip along a leg opening, laid on the drawn outline itself so no cotton shows outside it."""
    t = P["trim"]
    right = [(x, y) for x, y in outline if x > 0]
    k = max(range(len(right)), key=lambda i: (right[i][0], right[i][1]))
    edge = [p for p in right[k:] if p[0] > P["cr"] - t * 0.8 and p[1] >= right[k][1]]
    inner = []
    for i, (x, y) in enumerate(edge):
        (ax, ay), (bx, by) = edge[max(0, i - 2)], edge[min(len(edge) - 1, i + 2)]
        n = math.hypot(bx - ax, by - ay) or 1.0
        inner.append((x + (by - ay) / n * -t, y + (bx - ax) / n * t))
    y0 = edge[0][1] - t * 1.1
    low = max(y for _x, y in edge)
    inner = ([(side_x(P, y0) - 0.3, y0)]
             + [(x, y) for x, y in inner if x < P["side"][0] - t * 1.7 and y < low - t * 1.5]
             + [(P["cr"] - t * 1.1, low)])
    return [(x * sign, y) for x, y in edge + inner[::-1]]


def dip_y(P, x, hw):
    """The front waist edge: a shallow curve from the corners down to the middle."""
    return -P["H"] + P["dip"] * math.cos(max(-1.0, min(1.0, x / hw)) * math.pi / 2)


def band(P, y0=0.0, y1=1.0, inset=0.0, n=17):
    """The front waistband between two shares of its height."""
    def row(share):
        hw = side_x(P, -P["H"] + P["bw"] * share) + P["puff"] - inset
        return [(-hw + 2 * hw * i / (n - 1), dip_y(P, i * 2 / (n - 1) - 1, 1) + P["bw"] * share) for i in range(n)]
    return row(y0) + row(y1)[::-1]


def back(P, inset=0.0, n=17):
    """The inside back of the waist, seen over the front's dip."""
    hw = P["w"] + P["puff"] - inset
    xs = [-hw + 2 * hw * i / (n - 1) for i in range(n)]
    return [(x, dip_y(P, x, hw) + 2) for x in xs] + [(hw, -P["H"]), (-hw, -P["H"])]


def seams(r, P, curved, fill):
    """The upside-down Y: down from the band, then out to both leg openings."""
    top, fy = -P["H"] + P["dip"] + P["bw"] - 1, P["fork"]
    edge = leg_edge(P, curved)
    end = min(edge, key=lambda p: abs(p[1] - fy * 0.42))
    ex, ey = end[0] - P["trim"] * 0.8, end[1] - P["trim"] * 0.5
    join = "round" if curved else "mitre"
    r.poly(thick([(0, top), (0, fy)], P["seam"], join=join), fill, stroke="none")
    for s in (1, -1):
        arm = [(0, fy), (ex * 0.42 * s, fy + (ey - fy) * 0.34), (ex * s, ey)]
        r.poly(thick(_spline(arm, per=6, closed=False) if curved else [arm[0], arm[2]], P["seam"], join=join), fill,
               stroke="none")


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    pts = [(P["w"], -P["H"]), P["side"]] + P["leg"] + [(P["cr"], 0)]
    out = soft(pts + _mirror(pts)[::-1], [8, 9, 14, 14, 9] + [9, 14, 14, 9, 8], count=110)
    body.poly(out, "$cotton", smooth=True)
    seams(r, P, True, "$cotton.shade")
    for s in (1, -1):
        r.poly(binding(P, out, s), "$trim", stroke="none")
    r.poly(back(P, 6), "$cotton.shade", stroke="none")
    r.poly(even(fillet(band(P), [9] + [0] * 15 + [9, 9] + [0] * 15 + [9]), 3), "$trim", smooth=True)


def draw_simple(r, J, P):
    body = part(r, J, "body")
    out = fillet(hull(P, False), [2, 3, 6, 3, 3, 6, 3, 2], 3)
    body.poly(out, "$cotton")
    # one straight cut down the lower right
    (sx, sy), (lx, ly) = P["side"], P["leg"][0]
    y0 = -P["H"] + P["bw"] + 2
    r.poly([(side_x(P, y0) - 1, y0), (sx - 1, sy), (lx, ly), (P["cr"] - 2, -1), (8, -1), (56, y0)], "$cotton.shade",
           stroke="none")
    seams(r, P, False, "$seam")
    for s in (1, -1):
        r.poly(binding(P, out, s), "$trim", stroke="none")
    r.poly(back(P), "$cotton.shade")
    r.poly(band(P), "$trim")


def draw_professional(r, J, P):
    body = part(r, J, "body")
    out = hull(P, True)
    body.poly(out, "$cotton")
    H, edge = P["H"], leg_edge(P, True)
    y0 = -H + P["bw"]
    # far side, creases from the leg openings, a light streak
    r.poly([(side_x(P, y0) - 0.6, y0), (P["side"][0] - 0.6, P["side"][1])] + edge[1:-1]
           + [(edge[-1][0], -0.6), (9, -0.6), (19, -30), (37, -56), (57, -76), (61, y0)], "$cotton.shade", stroke="none")
    for s in (1, -1):
        r.poly(ribbon([(44 * s, -52), (37 * s, -60), (27 * s, -65)], 3.0, 0.7, tip=3), "$cotton.shade", stroke="none")
        r.poly(ribbon([(65 * s, -72), (56 * s, -79), (45 * s, -82)], 2.6, 0.7, tip=3), "$cotton.shade", stroke="none")
    r.poly(soft([(-69, -99), (-64.5, -99), (-67, -82), (-72, -82)], 2, count=20), "$cotton.light", smooth=True,
           stroke="none")
    seams(r, P, True, "$cotton.shade")
    for s in (1, -1):
        r.poly(binding(P, out, s), "$trim")
    r.poly(back(P), "$cotton.shade")
    r.poly(band(P), "$trim")
    r.poly(band(P, 0.36, 0.6, inset=0.8), "$cotton", stroke="none")


COLOURS = {
    "rounded": {"cotton": "#3d8bff", "trim": "#fff3dc", "line": "#143468"},
    "simple": {"cotton": "#3d8bff", "trim": "#fff3dc", "seam": "#2a5fb8", "line": "#22498c"},
    "professional": {"cotton": "#3a7cc4", "trim": "#eef1f5", "line": "#17324f"},
}
VARIANTS = {
    "red": {
        "rounded": {"cotton": "#e8443a", "line": "#5a1410"},
        "simple": {"cotton": "#e8443a", "seam": "#a52d26", "line": "#8a2620"},
        "professional": {"cotton": "#c94a3f", "line": "#521d18"}},
    "white": {
        "rounded": {"cotton": "#f4f6fa", "trim": "#8fc0ff", "line": "#2f3a48"},
        "simple": {"cotton": "#f4f6fa", "trim": "#8fc0ff", "seam": "#aeb7c4", "line": "#4b586a"},
        "professional": {"cotton": "#f0f2f5", "trim": "#a9c3e0", "line": "#3a4656"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.14, "simple": 1.12, "professional": 1.08}
LOOK = {"rounded": "a puffy cushion shape with a fat overhanging band, flat bright cotton",
        "simple": "a straight-cut card shape with a hard straight shade",
        "professional": "a real-ratio contour with a striped band, a shade side and creases"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Briefs", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    _x0, y0, _x1, y1 = bounds(r.shapes())
    r.wear("hips", "top", fit=FIT[style], spot=(0.0, y0 + 0.08 * (y1 - y0)))
    r.data["description"] = (
        f"{style.capitalize()} blue briefs (underpants) from the front, pale waistband and leg binding: {LOOK[style]}. "
        "One piece (float / shake move it; it does not bend with a walking wearer's legs). " + r.wear_text()
        + " Colour variants red, white.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2", "briefs"),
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
        sheet.save(os.path.join(a.out, f"briefs-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
