#!/usr/bin/env python3
"""Anger symbol in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole mark: four curved strokes round an open centre, the lowest point on y 0),
  the same in every style; the built-in ``pulse`` (its default motion: a throbbing vein) grows it about the
  drawing centre;
- ``PROPS``: proportions per style (reach, centre gap, stroke width at the bend and at the tips, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/anger_symbol.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/anger_symbol.py --style simple --save

The mark: four curved strokes, one per quadrant, each bending towards the centre with both ends running out
along the axes, so four open gaps meet in a cross. Styles differ by shape language: rounded = four fat soft
bean strokes with round ends, bright red, thick deep ink, flat; simple = faceted strokes (a few straight
segments, cut ends) with one straight chord shading the lower right of the whole mark; professional = slim
strokes tapering to points, the side away from the light in the shade tone, a white gloss streak on the upper-left
stroke.
No face. An effect next to a character: attach it to the head ({"attach": {"to": <id>, "part": "head", "point":
"top", "at": [dx, dy]}}); it casts no ground shadow (items row). Nominal size h 20 cm: scale it in the scene.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, soft  # noqa: E402

META = dict(id="anger_symbol", name="anger symbol", emoji="1F4A2", group="smileys_emotion", subgroup="emotion",
            tags=["anger", "angry", "mad", "vein", "comic", "effect", "emotion", "symbol"], kind="prop",
            template="object_rigid", size_cm={"h": 20, "w": 20}, drawn="side", main="mark", tier=1)

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"R": 64, "g": 15, "bend": 0.3, "flare": 9, "w": 22, "wt": 11, "n": 16},
    "simple": {"R": 66, "g": 12, "bend": 0.3, "flare": 9, "w": 18, "wt": 8, "n": 5},
    "professional": {"R": 66, "g": 9, "bend": 0.28, "flare": 9, "w": 14, "wt": 0.8, "n": 24},
}


def centre(P):
    """The mark's centre: the lowest stroke's tip (R + half the tip width) on y 0."""
    return 0.0, -(P["R"] + P["wt"] / 2 + 1)


def joints(P):
    return {"body": centre(P)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def _bez(p0, p1, p2, p3, t):
    u = 1 - t
    return (u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1])


def stroke(P, C, q, n=None, frac=(0.0, 1.0), side=0.0, inner=None, away=0.0):
    """One stroke's closed outline in quadrant q (0 upper right, 1 lower right, 2 lower left, 3 upper left).

    Centre line: a cubic from the tip by the vertical axis, bent in towards the centre, to the tip by the
    horizontal axis (canonical upper right, y down), turned by 90 deg x q about C. Width w at the bend easing to
    wt at the tips. ``frac`` = the t range drawn; ``side`` / ``inner`` = a strip between two offsets (in half
    widths, -1 = the centre-facing edge, +1 = the outer edge) for shade and gloss; ``away`` > 0 = a strip from the
    centre line to the edge facing away from the top-left light, that wide, thinning to nothing where the stroke
    turns side-on to the light."""
    R, g, k = P["R"], P["g"], P["bend"]
    n = n or P["n"]
    a = (g + P["flare"], -R)
    b = (R, -(g + P["flare"]))
    c1 = (g, -R * k)
    c2 = (R * k, -g)
    t0, t1 = frac
    ang = math.radians(90 * q)
    ca, sa = math.cos(ang), math.sin(ang)
    ts = [t0 + (t1 - t0) * i / (n - 1) for i in range(n)]
    cl = [_bez(a, c1, c2, b, t) for t in ts]
    out_e, in_e = [], []
    for i, t in enumerate(ts):
        ta = _bez(a, c1, c2, b, min(1.0, t + 0.01))
        tb = _bez(a, c1, c2, b, max(0.0, t - 0.01))
        dx, dy = ta[0] - tb[0], ta[1] - tb[1]
        dl = math.hypot(dx, dy) or 1.0
        nx, ny = dy / dl, -dx / dl
        hw = (P["wt"] + (P["w"] - P["wt"]) * math.sin(math.pi * t) ** 0.9) / 2
        lo, hi = (-1.0, 1.0) if inner is None else (inner, side)
        if away:
            d = ((nx * ca - ny * sa) + (nx * sa + ny * ca)) / math.sqrt(2)
            lo, hi = 0.0, away * max(-1.0, min(1.0, 1.8 * d))
        x, y = cl[i]
        out_e.append((x + nx * hw * hi, y + ny * hw * hi))
        in_e.append((x + nx * hw * lo, y + ny * hw * lo))
    pts = out_e + in_e[::-1]
    cx, cy = C
    return [(round(cx + x * ca - y * sa, 2), round(cy + x * sa + y * ca, 2)) for x, y in pts]


def draw_rounded(r, J, P):
    C = J["body"]
    body = part(r, J, "body")
    for q in range(4):
        body.poly(soft(stroke(P, C, q), 9, count=30), "$mark", smooth=True)


def draw_simple(r, J, P):
    C = J["body"]
    cx, cy = C
    body = part(r, J, "body")
    shapes = [stroke(P, C, q) for q in range(4)]
    for s in shapes:
        body.poly(s, "$mark")
    a, b = (cx - 90 + 10, cy + 90 + 10), (cx + 90 + 10, cy - 90 + 10)

    def dark_side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0

    for s in shapes:
        sides = [dark_side(p) for p in s]
        if all(sides):
            r.poly(s, "$mark.shade", stroke="none")
        elif any(sides):
            lit, dark = chord_split(s, a, b, least=6)
            if dark:
                r.poly(dark, "$mark.shade", stroke="none")


def draw_professional(r, J, P):
    C = J["body"]
    body = part(r, J, "body")
    for q in range(4):
        body.poly(stroke(P, C, q), "$mark")
    for q in range(4):
        r.poly(stroke(P, C, q, frac=(0.03, 0.97), away=0.9), "$mark.shade", stroke="none")
    r.poly(stroke(P, C, 3, n=10, frac=(0.6, 0.86), side=0.66, inner=0.12), "#ffffff", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"mark": "#e8443a", "line": "#5a1410"},
    "simple": {"mark": "#e8443a", "line": "#8c2620"},
    "professional": {"mark": "#c94a3f", "line": "#521d18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "four fat soft vein strokes", "simple": "four faceted vein strokes with a straight-chord shade",
        "professional": "four slim tapered vein strokes, shaded on the far side, with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Anger symbol", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} anger symbol: {LOOK[style]}. One piece (pulse throbs it; spin / "
                             "float move it). No face. An effect beside a character: attach it to the head, point "
                             "top, offset up and to the side. Nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "anger_symbol"),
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
        sheet.save(os.path.join(a.out, f"anger_symbol-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
