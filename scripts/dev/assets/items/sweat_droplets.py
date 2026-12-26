#!/usr/bin/env python3
"""Sweat droplets in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, the whole spray: three teardrops flying up and out from one point at the lower left,
  each tip trailing back towards it, the lowest point on y 0), the same in every style; the built-in ``pulse``
  (its default motion: the drops pop out) grows it about the drawing centre;
- ``PROPS``: proportions per style (drop sizes, tail length, side bulge, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/sweat_droplets.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/sweat_droplets.py --style simple --save

Styles differ by shape language: rounded = three fat soft drops (round end, short soft tail), bright sky blue,
thick deep ink, one soft shade crescent on the lower right of each round end, no gloss; simple = faceted drops
(a few straight cuts round the end, a sharp tail) with one straight chord shading the lower right of each;
professional = slim real drops with a long tapering tail, a hard shade crescent on the lower right and a white
gloss streak on the upper left of each.
No face. An effect next to a character: attach it to the head ({"attach": {"to": <id>, "part": "head", "point":
"top", "at": [dx, dy]}}; mirror it with scale_x -1 for the other side); it casts no ground shadow (items row).
Nominal size h 20 cm: scale it in the scene.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, soft  # noqa: E402

META = dict(id="sweat_droplets", name="sweat droplets", emoji="1F4A6", group="smileys_emotion", subgroup="emotion",
            tags=["sweat", "drops", "droplets", "water", "splash", "nervous", "effort", "comic", "effect",
                  "emotion", "symbol"], kind="prop", template="object_rigid", drawn="side", main="water", tier=1)
SIZE_H_CM = 20

SKELETON = {"body": (None, 0)}

ORIGIN = (-44.0, 0.0)
DROPS = (((22.0, -70.0), 1.0),
         ((-38.0, -108.0), 0.62),
         ((62.0, -12.0), 0.45))
PROPS = {
    "rounded": {"R": 33, "tail": 1.75, "bulge": 0.16, "arc": 28},
    "simple": {"R": 29, "tail": 1.9, "bulge": 0.0, "arc": 7},
    "professional": {"R": 27, "tail": 2.15, "bulge": 0.1, "arc": 36},
}


def joints(P):
    return {"body": (10.0, -60.0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def drops(P):
    """Each drop: (centre, radius, unit flight direction, tail length) for this style's sizes."""
    out = []
    for (cx, cy), k in DROPS:
        dx, dy = cx - ORIGIN[0], cy - ORIGIN[1]
        dl = math.hypot(dx, dy)
        R = P["R"] * k
        out.append(((cx, cy), R, (dx / dl, dy / dl), R * P["tail"]))
    return out


def drop_outline(C, R, d, L, arc, bulge, tip_pts=6):
    """A teardrop: a round end (radius R about C) and a tail tip L behind it (against the flight direction d);
    the sides run tangent from the tip to the round end, curved out by ``bulge`` x R. Closed point list."""
    cx, cy = C
    ux, uy = d
    vx, vy = -uy, ux
    alpha = math.acos(min(0.99, R / L))

    def at(u, v):
        return (cx + ux * u + vx * v, cy + uy * u + vy * v)
    tip = (-L, 0.0)
    a0 = math.pi - alpha
    pts = []
    for i in range(arc + 1):
        t = a0 - (2 * a0) * i / arc
        pts.append((R * math.cos(t), R * math.sin(t)))
    t1, t2 = pts[-1], pts[0]

    def side(p, q, n):
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        sx, sy = q[0] - p[0], q[1] - p[1]
        sl = math.hypot(sx, sy) or 1.0
        nx, ny = sy / sl, -sx / sl
        if nx * mx + ny * my < 0:
            nx, ny = -nx, -ny
        ctrl = (mx + nx * bulge * R, my + ny * bulge * R)
        res = []
        for j in range(1, n):
            s = j / n
            res.append(((1 - s) ** 2 * p[0] + 2 * (1 - s) * s * ctrl[0] + s * s * q[0],
                        (1 - s) ** 2 * p[1] + 2 * (1 - s) * s * ctrl[1] + s * s * q[1]))
        return res
    local = pts + (side(t1, tip, tip_pts) if bulge else []) + [tip] + (side(tip, t2, tip_pts) if bulge else [])
    return [(round(at(u, v)[0], 2), round(at(u, v)[1], 2)) for u, v in local]


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    for C, R, d, L in drops(P):
        out = drop_outline(C, R, d, L, P["arc"], P["bulge"])
        body.poly(soft(out, 7, count=34), "$water", smooth=True)
    for C, R, d, L in drops(P):
        k = R - 5.0
        r.poly(crescent(C[0], C[1], k, k, -10, 125, R * 0.42, n=22), "$water.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    body = part(r, J, "body")
    outs = []
    for C, R, d, L in drops(P):
        out = drop_outline(C, R, d, L, P["arc"], 0.0)
        body.poly(out, "$water")
        outs.append((C, R, out))
    for C, R, out in outs:
        cx, cy = C
        off = R * 0.42
        a = (cx - R * 1.6 + off, cy + R * 1.6 + off)
        b = (cx + R * 1.6 + off, cy - R * 1.6 + off)
        lit, dark = chord_split(out, a, b, least=5)
        if dark:
            r.poly(dark, "$water.shade", stroke="none")


def draw_professional(r, J, P):
    body = part(r, J, "body")
    for C, R, d, L in drops(P):
        body.poly(drop_outline(C, R, d, L, P["arc"], P["bulge"]), "$water", smooth=False)
    for C, R, d, L in drops(P):
        k = R - 2.0
        r.poly(crescent(C[0], C[1], k, k, -10, 115, R * 0.36, n=22), "$water.shade", stroke="none")
    for C, R, d, L in drops(P):
        k = R * 0.66
        r.poly(crescent(C[0], C[1], k, k, 195, 255, max(2.4, R * 0.16), n=12), "#ffffff", smooth=True,
               stroke="none")


COLOURS = {
    "rounded": {"water": "#45adff", "line": "#0c3a66"},
    "simple": {"water": "#4fb0f0", "line": "#1d5e8e"},
    "professional": {"water": "#5a9fd4", "line": "#203f58"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "three fat soft drops with a soft shade crescent",
        "simple": "three faceted drops with a straight-chord shade",
        "professional": "three slim long-tailed drops, shaded lower right, with gloss streaks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sweat droplets", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": SIZE_H_CM, "w": 22}, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} sweat droplets: {LOOK[style]}, flying up and out from the lower "
                             "left. One piece (pulse pops it; spin / float move it). No face. An effect beside a "
                             "character: attach it to the head, point top, offset up and to the side (mirror it for "
                             "the other side). Nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "sweat_droplets"),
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
        sheet.save(os.path.join(a.out, f"sweat_droplets-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
