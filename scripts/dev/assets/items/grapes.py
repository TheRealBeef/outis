#!/usr/bin/env python3
"""Grapes in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the bunch, its lowest berry on y 0) + prop (stalk and leaf, sways), the same in
  every style;
- ``PROPS``: proportions per style (berry rows, berry size, spacing, stalk / leaf size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the green colour variant.

    python scripts/dev/assets/items/grapes.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/grapes.py --style simple --save

Styles differ by shape language: rounded = big round berries set a little apart over a shade-tone core, a soft
crescent on each, a thick capsule stalk and a soft three-lobed leaf, no gloss; simple = octagon berries, each cut
by one straight-chord shade, a tapered quad stalk and a pointed faceted leaf; professional = many smaller oval
berries overlapping at real ratio (each edged, hard shade crescent, white gloss streak on the front ones), a slim
stalk with a tendril and a five-lobed leaf with a midrib.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="grapes", name="grapes", emoji="1F347", group="food_drink", subgroup="food-fruit",
            tags=["grapes", "grape", "fruit", "food", "purple", "bunch", "vine", "wine"], kind="food",
            template="object_rigid", drawn="side", main="grape", tier=1, aliases=["grape", "bunch of grapes"])

SKELETON = {"body": (None, 0), "prop": ("body", 2)}

PROPS = {
    "rounded": {"rows": [3, 4, 3, 2, 1], "R": 15.5, "dx": 35, "dy": 30.5, "stalk": 26, "stalk_w": 6.5, "leaf": 54,
                "size": {"h": 18, "w": 13, "d": 10}},
    "simple": {"rows": [3, 4, 3, 2, 1], "R": 15, "dx": 35, "dy": 30.5, "stalk": 28, "stalk_w": 9, "leaf": 52,
               "size": {"h": 18, "w": 13, "d": 10}},
    "professional": {"rows": [4, 5, 4, 3, 2, 1], "rx": 11.8, "ry": 13.2, "dx": 22.5, "dy": 21, "stalk": 26,
                     "stalk_w": 4, "leaf": 50, "size": {"h": 18, "w": 12, "d": 10}},
}


def berries(P):
    """Berry centres (x, y) row by row, the lowest berry's bottom on y 0, centred on x 0."""
    rows, dx, dy = P["rows"], P["dx"], P["dy"]
    ry = P.get("ry", P.get("R"))
    out = []
    n = len(rows)
    for i, k in enumerate(rows):
        y = -ry - (n - 1 - i) * dy
        x0 = -(k - 1) * dx / 2
        if i and k == rows[i - 1]:
            x0 += dx / 2 * (1 if i % 2 else -1)
        out.extend((round(x0 + j * dx, 2), round(y, 2)) for j in range(k))
    return out


def top_y(P):
    return min(y for _, y in berries(P)) - P.get("ry", P.get("R"))


def joints(P):
    return {"body": (0, 0), "prop": (0, round(top_y(P) + 6, 2))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(round(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360.0 * i / n)), 2)) for i in range(n)]


def core(P, inset):
    """A shade-tone body behind the berries: the hull of the berry centres pushed out by inset."""
    pts = berries(P)
    cx = sum(x for x, _ in pts) / len(pts)
    cy = sum(y for _, y in pts) / len(pts)
    hull = _hull(pts)
    out = []
    for x, y in hull:
        d = math.hypot(x - cx, y - cy) or 1
        out.append((round(x + (x - cx) / d * inset, 2), round(y + (y - cy) / d * inset, 2)))
    return out


def _hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def leaf_pts(J, L, lobes, ang_deg, side=1, sharp=False):
    """A vine leaf from the stalk, out to the side and up: lobes = 3 or 5; points around its edge."""
    sx, sy = J["prop"]
    ax, ay = sx + side * 4, sy - 12
    ang = math.radians(ang_deg)
    ca, sa = math.cos(ang), math.sin(ang)

    def at(u, v):
        return (round(ax + side * (u * L * ca - v * L * sa), 2), round(ay + u * L * sa + v * L * ca, 2))
    if lobes == 3:
        prof = [(0, 0), (0.12, -0.22), (0.38, -0.36), (0.55, -0.2), (0.8, -0.24), (1, 0),
                (0.8, 0.22), (0.55, 0.18), (0.38, 0.34), (0.12, 0.2)]
    else:
        prof = [(0, 0), (0.1, -0.2), (0.28, -0.4), (0.4, -0.24), (0.56, -0.36), (0.66, -0.16), (0.82, -0.2),
                (1, 0), (0.82, 0.18), (0.66, 0.14), (0.56, 0.32), (0.4, 0.2), (0.28, 0.36), (0.1, 0.18)]
    if sharp:
        prof = [(0, 0), (0.2, -0.3), (0.45, -0.32), (0.55, -0.16), (1, 0), (0.55, 0.16), (0.45, 0.3),
                (0.2, 0.28)]
    return [at(u, v) for u, v in prof], at


def draw_rounded(r, J, P):
    R = P["R"]
    pts = berries(P)
    part(r, J, "body")
    r.poly(core(P, R * 0.45), "$core", smooth=True)
    for x, y in pts:
        r.circle(x, y, R, "$grape")
        r.poly(crescent(x, y, R - 3, R - 3, -20, 125, R * 0.5), "$grape.shade", smooth=True, stroke="none")
    sx, sy = J["prop"]
    part(r, J, "prop")
    r.capsule((sx, sy + 4), (sx + 4, sy - P["stalk"]), P["stalk_w"], P["stalk_w"] * 0.8, "$stalk")
    lp, _ = leaf_pts(J, P["leaf"], 3, -28, side=1)
    r.poly(lp, "$leaf", smooth=True)


def draw_simple(r, J, P):
    R = P["R"]
    pts = berries(P)
    part(r, J, "body")
    r.poly(core(P, R * 0.45), "$core")
    for x, y in pts:
        face = ngon(x, y, R, R, 8, 22.5)
        lit, dark = chord_split(face, (x - R * 0.35, y + R), (x + R, y - R * 0.2), least=4)
        r.poly(face, "$grape")
        if dark:
            r.poly(dark, "$grape.shade", stroke="none")
    sx, sy = J["prop"]
    L, w = P["stalk"], P["stalk_w"]
    part(r, J, "prop")
    r.poly([(sx - w / 2, sy + 5), (sx + w / 2, sy + 5), (sx + 3 + w * 0.32, sy - L), (sx + 3 - w * 0.32, sy - L)],
           "$stalk")
    lp, at = leaf_pts(J, P["leaf"], 3, -28, side=1, sharp=True)
    r.poly(lp, "$leaf")
    lit, dark = chord_split(lp, at(0, 0.05), at(1, 0.05), least=4)
    if dark:
        r.poly(dark, "$leaf.shade", stroke="none")


def draw_professional(r, J, P):
    rx, ry = P["rx"], P["ry"]
    pts = berries(P)
    part(r, J, "body")
    r.poly(core(P, rx * 0.4), "$grape.shade", smooth=True)
    for j, (x, y) in enumerate(pts):
        r.ellipse(x, y, rx, ry, "$grape")
        r.poly(crescent(x, y, rx - 1.2, ry - 1.2, -20, 120, rx * 0.34), "$grape.shade", smooth=True, stroke="none")
        if j % 2 == 0:
            r.ellipse(x - rx * 0.42, y - ry * 0.46, 1.7, 4.2, "#ffffff", rotate=34, stroke="none")
    sx, sy = J["prop"]
    L, w = P["stalk"], P["stalk_w"]
    part(r, J, "prop")
    r.poly([(sx - w / 2, sy + 6), (sx + w / 2, sy + 6), (sx + 2 + w * 0.3, sy - L), (sx + 2 - w * 0.3, sy - L)],
           "$stalk")
    lp, at = leaf_pts(J, P["leaf"], 5, -24, side=1)
    r.poly(lp, "$leaf", smooth=True)
    r.poly([at(0.02, 0.0), at(0.5, -0.015), at(0.92, 0.0), at(0.5, 0.015)], "$leaf.shade", stroke="none")
    r.poly([at(0.35, 0.0), at(0.5, 0.0), at(0.62, 0.22), at(0.58, 0.23)], "$leaf.shade", stroke="none")
    tx, ty = sx - 1, sy - L * 0.55
    mid = [(tx - 3 * u, ty - 1.5 * u) for u in (0, 1, 2)]
    cx, cy = tx - 12, ty - 2
    for k in range(1, 15):
        th = math.pi * 0.15 + k * 0.42
        rr = 7.0 * (1 - k / 19)
        mid.append((cx + rr * math.cos(th), cy - rr * math.sin(th)))
    side_a, side_b = [], []
    for i, (x, y) in enumerate(mid):
        q = mid[min(i + 1, len(mid) - 1)] if i < len(mid) - 1 else mid[i]
        p0 = mid[i - 1] if i else mid[0]
        dx_, dy_ = q[0] - p0[0], q[1] - p0[1]
        d = math.hypot(dx_, dy_) or 1
        hw = 1.5 * (1 - 0.6 * i / (len(mid) - 1))
        side_a.append((round(x - dy_ / d * hw, 2), round(y + dx_ / d * hw, 2)))
        side_b.append((round(x + dy_ / d * hw, 2), round(y - dx_ / d * hw, 2)))
    r.poly(side_a + side_b[::-1], "$stalk", stroke="none")


COLOURS = {
    "rounded": {"grape": "#9b6bff", "core": "#5a36b8", "stalk": "#a07a3c", "leaf": "#5cc46a", "line": "#2f1d5c"},
    "simple": {"grape": "#9b6bff", "core": "#6a45c4", "stalk": "#a07a3c", "leaf": "#5cc46a", "line": "#4f3597"},
    "professional": {"grape": "#7b5ea8", "stalk": "#8a6a3c", "leaf": "#4e9a58", "line": "#31254a"},
}
GREEN = {
    "rounded": {"grape": "#9ad65a", "core": "#4f8a26", "leaf": "#3d8f4a", "line": "#2a4a14"},
    "simple": {"grape": "#9ad65a", "core": "#5f9a2e", "leaf": "#3d8f4a", "line": "#4c7a22"},
    "professional": {"grape": "#8fb85a", "leaf": "#3e7a46", "line": "#36481f"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "big round berries over a darker core with a soft three-lobed leaf",
        "simple": "octagon berries each cut by a straight shade, a pointed leaf",
        "professional": "many overlapping oval berries with gloss streaks, a five-lobed leaf and a tendril"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Grapes", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "green", colours=GREEN[style])
    r.data["description"] = (f"{style.capitalize()} bunch of purple grapes, side view: {LOOK[style]}; "
                             "the stalk and leaf sway; colour variant green.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "grapes"),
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
        sheet.save(os.path.join(a.out, f"grapes-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
