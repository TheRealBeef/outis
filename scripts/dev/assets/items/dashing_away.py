#!/usr/bin/env python3
"""Dashing away (a puff of air with speed streaks) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole mark: a cluster of round puffs on the left, three speed streaks running out
  to the right, the lowest point on y 0), the same in every style; its default motion ``drift`` (items row)
  slides it sideways, pulse / float also suit it;
- ``PROPS``: proportions per style (puff circles, streak rows, streak widths, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/dashing_away.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/dashing_away.py --style simple --save

The mark: what something leaves behind as it dashes off to the right: a few round puffs of air bunched on the
left, the biggest in the middle, and three speed streaks running out of their right side, tapering away.
Styles differ by shape language: rounded = fat overlapping puff circles and pill streaks with round ends, thick
deep ink, one soft shade crescent low right on the big puff; simple = faceted puffs (straight cuts) and tapered
streaks with cut ends, one straight chord shading the lower right of the puffs; professional = one smooth puff
contour, slim streaks tapering to points, a hard shade low right on each puff and a light gloss streak top left.
No face. An effect beside a character: attach it to the side it ran from ({"attach": {"to": <id>, "point":
"left", "at": [dx, dy]}}, mirrored with flip when the character faces left); it casts no ground shadow (items
row). Nominal size h 20 cm: scale it in the scene.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="dashing_away", name="dashing away", emoji="1F4A8", group="smileys_emotion", subgroup="emotion",
            tags=["dash", "dashing", "puff", "air", "speed", "run", "fast", "gone", "comic", "effect", "emotion",
                  "symbol"],
            kind="prop", template="object_rigid", size_cm={"h": 20, "w": 36}, drawn="side", main="puff", tier=1)

# part id: (parent, z); one rigid piece (drift / pulse / float move the whole drawing); the streaks are their
# own part behind the puffs (no std: it never moves on its own), so the puff rim laps over their roots
SKELETON = {"body": (None, 0), "streaks": ("body", -1)}

PROPS = {
    "rounded": {"puffs": [(-30, -62, 40), (-70, -44, 28), (8, -86, 26), (12, -42, 28)],
                "streaks": [(-98, 22, 84), (-64, 16, 98), (-30, 28, 74)], "sw": 15, "st": 10},
    "simple": {"puffs": [(-30, -62, 40), (-70, -44, 28), (8, -86, 26), (12, -42, 28)],
               "streaks": [(-98, 22, 86), (-64, 16, 100), (-30, 28, 76)], "sw": 14, "st": 6, "n": 10},
    "professional": {"puffs": [(-30, -62, 38), (-70, -44, 26), (6, -86, 25), (10, -42, 27), (-54, -84, 20)],
                     "streaks": [(-98, 20, 82), (-64, 14, 96), (-30, 26, 72)], "sw": 10, "st": 0.6},
}


def joints(P):
    xs = [c[0] for c in P["puffs"]]
    return {"body": (round(sum(xs) / len(xs), 1), -55.0), "streaks": (float(P["streaks"][1][1]), -64.0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def circle_pts(cx, cy, rad, n, a0=0.0):
    return [(round(cx + rad * math.cos(a0 + 2 * math.pi * i / n), 2),
             round(cy + rad * math.sin(a0 + 2 * math.pi * i / n), 2)) for i in range(n)]


def puff_union(puffs, n=96):
    """The cluster's outer contour: every puff's rim points that lie outside the other puffs, sorted round the
    cluster centre (the cluster is star-shaped from there)."""
    cx = sum(p[0] for p in puffs) / len(puffs)
    cy = sum(p[1] for p in puffs) / len(puffs)
    pts = []
    for i, (x, y, rad) in enumerate(puffs):
        for px, py in circle_pts(x, y, rad, n):
            if all(math.hypot(px - ox, py - oy) >= orad - 0.01 for j, (ox, oy, orad) in enumerate(puffs) if j != i):
                pts.append((px, py))
    pts.sort(key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    return pts


def streak(y, x0, x1, w0, w1, slant=0.0):
    return [(x0, y - w0 / 2), (x1 + slant, y - w1 / 2), (x1 - slant, y + w1 / 2), (x0, y + w0 / 2)]


def pointed_streak(y, x0, x1, w0, n=10):
    """Professional: a slim streak, full width at the root, its lower edge curving up into a point at the tip."""
    top = [(x0 + (x1 - x0) * i / n, y - w0 / 2 + (w0 * 0.15) * (i / n) ** 1.5) for i in range(n + 1)]
    bot = [(x0 + (x1 - x0) * i / n, y + w0 / 2 - (w0 * 0.85) * (i / n) ** 1.2) for i in range(n + 1)]
    return [(round(x, 2), round(yy, 2)) for x, yy in top + bot[::-1]]


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    big = max(P["puffs"], key=lambda p: p[2])
    body.circle(big[0], big[1], big[2], "$puff")
    for cx, cy, rad in P["puffs"]:
        if (cx, cy, rad) != big:
            r.circle(cx, cy, rad, "$puff")
    cx, cy, rad = big
    r.poly(crescent(cx, cy, rad - 6, rad - 6, 20, 120, 11), "$puff.shade", smooth=True, stroke="none")
    part(r, J, "streaks")
    for y, x0, x1 in P["streaks"]:
        r.capsule((x0 - 20, y), (x1, y), P["sw"] / 2, P["st"] / 2, fill="$puff")


def draw_simple(r, J, P):
    body = part(r, J, "body")
    puffs = sorted(P["puffs"], key=lambda p: -p[2])
    shapes = [circle_pts(cx, cy, rad, P["n"], a0=math.pi / P["n"]) for cx, cy, rad in puffs]
    body.poly(shapes[0], "$puff")
    for s in shapes[1:]:
        r.poly(s, "$puff")
    bx, by = puffs[0][0], puffs[0][1]
    a, b = (bx - 95, by + 142), (bx + 125, by - 38)

    def dark_side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0

    for s in shapes:
        sides = [dark_side(p) for p in s]
        if all(sides):
            r.poly(s, "$puff.shade", stroke="none")
        elif any(sides):
            _lit, dark = chord_split(s, a, b, least=6)
            if dark:
                r.poly(dark, "$puff.shade", stroke="none")
    part(r, J, "streaks")
    for y, x0, x1 in P["streaks"]:
        r.poly(streak(y, x0 - 20, x1, P["sw"], P["st"], slant=3), "$puff")


def draw_professional(r, J, P):
    body = part(r, J, "body")
    body.poly(puff_union(P["puffs"]), "$puff")
    for cx, cy, rad in P["puffs"]:
        r.poly(crescent(cx, cy, rad - 3, rad - 3, 15, 115, rad * 0.26), "$puff.shade", stroke="none")
    cx, cy, rad = max(P["puffs"], key=lambda p: p[2])
    r.poly(crescent(cx, cy, rad - 8, rad - 8, 200, 250, 6), "$puff.light", smooth=True, stroke="none")
    part(r, J, "streaks")
    for y, x0, x1 in P["streaks"]:
        r.poly(pointed_streak(y, x0 - 20, x1, P["sw"]), "$puff")


COLOURS = {
    "rounded": {"puff": "#ffffff", "line": "#2c3a50"},
    "simple": {"puff": "#ffffff", "line": "#45546a"},
    "professional": {"puff": "#eef2f7", "line": "#4a5566"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat round puffs with pill speed streaks",
        "simple": "faceted puffs with tapered speed streaks and a straight-chord shade",
        "professional": "a smooth puff with slim pointed speed streaks, shaded low right, with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Dashing away", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} dashing away: {LOOK[style]}. One piece (drift slides it; pulse / "
                             "float also suit). No face. An effect beside a character: attach it on the side the "
                             "character ran from (point left, flipped for a left-facing one). Nominal size: scale "
                             "it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "dashing_away"),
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
        sheet.save(os.path.join(a.out, f"dashing_away-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
