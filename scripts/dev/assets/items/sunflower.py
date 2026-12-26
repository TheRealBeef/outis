#!/usr/bin/env python3
"""A sunflower in rounded / simple / professional from one shared structure (Manual/Agent/ Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A tall stem in three swaying
pieces, a near heart leaf and a far one, a big golden head (double petal ring round a dark seed disc) that
trails the stem; states rest / droop (the head nods over).

    python scripts/dev/assets/items/sunflower.py                        # every style: check sheets
    python scripts/dev/assets/items/sunflower.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the stem. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="sunflower", name="sunflower", emoji="1F33B", group="animals_nature", subgroup="plant-flower",
            tier=1, tags=["sunflower", "flower", "plant", "summer", "garden", "nature"], kind="plant",
            template="plant", size_cm={"h": 170, "w": 85}, drawn="side", main="petal",
            aliases=["helianthus", "sun flower"])

SKELETON = {
    "stem_1": (None, 0, None), "leaf_2": ("stem_1", -1, 0.15), "stem_2": ("stem_1", 0, 0.1),
    "leaf": ("stem_2", 1, 0.2), "stem_3": ("stem_2", 0, 0.18), "bloom": ("stem_3", 3, 0.26),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "leaf": "leaf", "bloom": "bloom"}

PROPS = {
    "rounded": {"by": 138, "R": 46, "rc": 22, "sw": 13, "st": 10, "bx": 6, "ll": 42, "lw": 30, "n": 12},
    "simple": {"by": 146, "R": 42, "rc": 20, "sw": 11, "st": 8, "bx": 5, "ll": 42, "lw": 28, "n": 12},
    "professional": {"by": 158, "R": 38, "rc": 18, "sw": 7, "st": 5, "bx": 7, "ll": 50, "lw": 30, "n": 16},
}


def joints(P):
    by, bx = P["by"], P["bx"]
    return {"stem_1": (0, 0), "stem_2": (0.6, -by * 0.38), "stem_3": (bx * 0.35, -by * 0.7),
            "bloom": (bx, -by + P["rc"]), "_head": (bx, -by), "leaf": (0.6, -by * 0.47), "leaf_2": (0, -by * 0.27)}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def polar(cx, cy, rr, deg):
    a = math.radians(deg)
    return (round(cx + rr * math.cos(a), 2), round(cy + rr * math.sin(a), 2))


def heart_leaf(at, length, width, deg, k=10, tip=0.85):
    """Broad heart-ish blade from its root at `at`, `length` long at `deg` (0 = right, 90 = down): widest near the
    base, tapering to a pointed tip. k samples per side (few = faceted)."""
    x0, y0 = at
    a = math.radians(deg)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    pts = []
    for side in (1, -1):
        rng = range(k + 1) if side == 1 else range(k, -1, -1)
        for j in rng:
            t = j / k
            w = width / 2 * math.sin(math.pi * min(1.0, t ** 0.62)) * (1 - tip * t ** 2.2) ** 0.5
            pts.append((round(x0 + ux * length * t + nx * w * side, 2), round(y0 + uy * length * t + ny * w * side, 2)))
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 0.5:
            out.append(p)
    if math.dist(out[0], out[-1]) < 0.5:
        out.pop()
    return out


def stem_quad(a, b, wa, wb):
    """A tapered straight stem piece from a (half width wa) to b (half width wb)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1
    nx, ny = -dy / n, dx / n
    return [[a[0] + nx * wa, a[1] + ny * wa], [b[0] + nx * wb, b[1] + ny * wb],
            [b[0] - nx * wb, b[1] - ny * wb], [a[0] - nx * wa, a[1] - ny * wa]]


def _stem_points(J, P):
    """Shared stem centre line: ground -> stem_2 -> stem_3 -> under the head; half widths along it."""
    (x2, y2), (x3, y3), (bx, by) = J["stem_2"], J["stem_3"], J["_head"]
    sw, st = P["sw"] / 2, P["st"] / 2
    w2 = sw + (st - sw) * 0.4
    w3 = sw + (st - sw) * 0.75
    return (0, 0), (x2, y2), (x3, y3), (bx, by), sw, w2, w3, st


def draw_rounded(r, J, P):
    g, s2, s3, top, w1, w2, w3, w4 = _stem_points(J, P)
    part(r, J, "stem_1").capsule([g[0], -w1], [s2[0], s2[1] - 5], w1, w2 + 0.6, "$stem")
    lx, ly = J["leaf_2"]
    part(r, J, "leaf_2").poly(heart_leaf((lx - 2, ly), P["ll"] * 0.9, P["lw"] * 0.9, 200), "$stem.shade",
                              smooth=True)
    part(r, J, "stem_2").capsule([s2[0], s2[1] + 5], [s3[0], s3[1] - 5], w2, w3 + 0.6, "$stem")
    lx, ly = J["leaf"]
    part(r, J, "leaf").poly(heart_leaf((lx + 2, ly), P["ll"], P["lw"], -18), "$stem", smooth=True)
    part(r, J, "stem_3").capsule([s3[0], s3[1] + 5], [top[0], top[1]], w3, w4, "$stem")
    part(r, J, "bloom")
    bx, by = J["_head"]
    R, rc, n = P["R"], P["rc"], P["n"]
    for i in range(n):
        a = 360 * (i + 0.5) / n - 90
        px, py = polar(bx, by, R * 0.6, a)
        r.ellipse(px, py, R * 0.36, R * 0.19, "$petal.shade", rotate=a)
    for i in range(n):
        a = 360 * i / n - 90
        px, py = polar(bx, by, R * 0.62, a)
        r.ellipse(px, py, R * 0.4, R * 0.2, "$petal", rotate=a)
    r.circle(bx, by, rc, "$disc")
    r.poly(crescent(bx, by, rc - 2, rc - 2, -20, 150, rc * 0.4), "$disc.shade", smooth=True, stroke="none")


def blade_ring(cx, cy, R, r_in, n, rot=-90.0, half=11.0):
    """One straight-sided ring of n pointed blades: notch at r_in between blades."""
    pts = []
    for i in range(n):
        a = rot + 360 * i / n
        pts += [polar(cx, cy, r_in, a - 180 / n), polar(cx, cy, R * 0.72, a - half), polar(cx, cy, R, a),
                polar(cx, cy, R * 0.72, a + half)]
    return pts


def draw_simple(r, J, P):
    g, s2, s3, top, w1, w2, w3, w4 = _stem_points(J, P)
    part(r, J, "stem_1").poly(stem_quad((g[0], 0), (s2[0], s2[1] - 6), w1, w2 + 0.6), "$stem")
    lx, ly = J["leaf_2"]
    part(r, J, "leaf_2").poly(heart_leaf((lx - 2, ly), P["ll"] * 0.9, P["lw"] * 0.9, 200, k=4), "$stem.shade")
    part(r, J, "stem_2").poly(stem_quad((s2[0], s2[1] + 5), (s3[0], s3[1] - 6), w2, w3 + 0.6), "$stem")
    lx, ly = J["leaf"]
    blade = heart_leaf((lx + 2, ly), P["ll"], P["lw"], -18, k=4)
    part(r, J, "leaf").poly(blade, "$stem")
    _, dark = chord_split(blade, (lx, ly + 4), (lx + P["ll"], ly - P["ll"] * 0.28), least=5)
    if dark:
        r.poly(dark, "$stem.shade", stroke="none")
    part(r, J, "stem_3").poly(stem_quad((s3[0], s3[1] + 5), top, w3, w4), "$stem")
    part(r, J, "bloom")
    bx, by = J["_head"]
    R, rc, n = P["R"], P["rc"], P["n"]
    back = blade_ring(bx, by, R * 0.86, rc, n, rot=-90 + 180 / n)
    r.poly(back, "$petal.shade")
    ring = blade_ring(bx, by, R, rc - 2, n)
    r.poly(ring, "$petal")
    _, dark = chord_split(ring, (bx - R * 0.3, by + R), (bx + R, by - R * 0.1), least=6)
    if dark:
        r.poly(dark, "$petal.shade", stroke="none")
    disc = [polar(bx, by, rc, 360 * i / 12 + 15) for i in range(12)]
    r.poly(disc, "$disc")
    _, dd = chord_split(disc, (bx - rc * 0.4, by + rc), (bx + rc, by - rc * 0.2), least=4)
    if dd:
        r.poly(dd, "$disc.shade", stroke="none")


def petal_ring(cx, cy, R, r_in, n, rot, sx=1.0, bulge=0.45):
    """SVG path: n slim pointed petals as one ring, each a cubic loop from notch to notch through its tip; sx
    squashes the ring sideways (the head turned a little)."""
    def p(rr, deg):
        x, y = polar(0, 0, rr, deg)
        return f"{cx + x * sx:.2f},{cy + y:.2f}"
    step = 360 / n
    d = f"M{p(r_in, rot - step / 2)}"
    for i in range(n):
        a = rot + step * i
        d += (f" C{p(R * 0.72, a - step * bulge)} {p(R * 0.92, a - step * 0.12)} {p(R, a)}"
              f" C{p(R * 0.92, a + step * 0.12)} {p(R * 0.72, a + step * bulge)} {p(r_in, a + step / 2)}")
    return d + " Z"


def draw_professional(r, J, P):
    g, s2, s3, top, w1, w2, w3, w4 = _stem_points(J, P)
    part(r, J, "stem_1").poly(stem_quad((g[0], 0), (s2[0], s2[1] - 6), w1, w2 + 0.3), "$stem")
    lx, ly = J["leaf_2"]
    far = heart_leaf((lx - 1, ly), P["ll"] * 0.9, P["lw"] * 0.85, 198)
    part(r, J, "leaf_2").poly(far, "$stem.shade", smooth=True)
    part(r, J, "stem_2").poly(stem_quad((s2[0], s2[1] + 5), (s3[0], s3[1] - 6), w2, w3 + 0.3), "$stem")
    lx, ly = J["leaf"]
    blade = heart_leaf((lx + 1, ly), P["ll"], P["lw"], -16)
    part(r, J, "leaf").poly(blade, "$stem", smooth=True)
    half = len(blade) // 2
    r.poly(blade[:half + 1], "$stem.shade", smooth=True, stroke="none")
    part(r, J, "stem_3").poly(stem_quad((s3[0], s3[1] + 5), top, w3, w4), "$stem")
    part(r, J, "bloom")
    bx, by = J["_head"]
    R, rc, n = P["R"], P["rc"], P["n"]
    sx = 0.94
    r.path(petal_ring(bx, by, R * 0.97, rc * 0.8, n, -90 + 180 / n, sx), "$petal.shade")
    r.path(petal_ring(bx, by, R * 0.88, rc * 0.8, n, -90, sx), "$petal")
    r.ellipse(bx, by, rc * sx, rc, "$disc")
    r.ellipse(bx + 1, by + 1, rc * 0.55 * sx, rc * 0.55, "$disc.shade", stroke="none")
    r.poly(crescent(bx, by, rc * sx - 1.2, rc - 1.2, -10, 160, rc * 0.32), "$disc.shade", smooth=True,
           stroke="none")
    r.ellipse(bx - rc * 0.38, by - rc * 0.5, rc * 0.36, rc * 0.12, "$disc.light", rotate=-30, stroke="none")


COLOURS = {
    "rounded": {"petal": "#ffc72e", "disc": "#8a5426", "stem": "#5cc46a", "line": "#5a4010"},
    "simple": {"petal": "#ffc83a", "disc": "#9a5f30", "stem": "#5cc46a", "line": "#866214"},
    "professional": {"petal": "#e2b843", "disc": "#7a4b2a", "stem": "#4e9a58", "line": "#5a4a1b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat oval petals over a shade back ring round a big button disc on a pill stem",
        "simple": "faceted ring of pointed blades, 12-facet disc, straight chord shade, straight stem pieces",
        "professional": "two rings of slim pointed petals, seed disc with shade and gloss, slim stem"}
DROOP = {"stem_2": 5, "stem_3": 20, "bloom": 38}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sunflower", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["merge_outline"] = ["stem_1", "stem_2", "stem_3", "leaf", "leaf_2"]
    r.state("rest", {pid: ({"rotate": 0, "scale_x": 1} if pid == "bloom" else {"rotate": 0}) for pid in DROOP})
    r.state("droop", {pid: ({"rotate": deg, "scale_x": 0.72} if pid == "bloom" else {"rotate": deg})
                       for pid, deg in DROOP.items()})
    r.data["description"] = (f"{style.capitalize()} sunflower, side view: {LOOK[style]}; stem_1 planted at the "
                             "ground, stem_2 / stem_3 and the head trail it as it sways; near heart leaf on "
                             "stem_2, far leaf (shade) on stem_1; states rest / droop (the head nods over).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "sunflower"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"sunflower-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
