#!/usr/bin/env python3
"""Droplet in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, one upright water drop: the round end down on y 0, the pointed tip up), the same in
  every style; its own motion ``drop`` (items row) drops it straight from above; state ``splash`` grows, in place of the
  drop, a flat puddle with small drops leaping out (``drop`` = the plain drawing), so a scene can let it land;
- ``PROPS``: proportions per style (round-end radius, tip length, side bulge, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes (drop + splash drawing);
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/droplet.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/droplet.py --style simple --save

Styles differ by shape language: rounded = one fat soft drop, bright sky blue, thick deep ink, one soft shade
crescent on the lower right of the round end, no gloss; simple = a faceted drop (straight cuts round the end, a
sharp tip) with one straight chord shading the lower right; professional = a slim real drop with a long fine tip,
a hard shade crescent on the lower right and a white gloss streak on the upper left.
No face, no ground shadow (sky & weather; items row). Stage size h 40 cm (big enough to read beside a person).

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, chord_split, crescent, soft  # noqa: E402

META = dict(id="droplet", name="droplet", emoji="1F4A7", group="travel_places", subgroup="sky & weather",
            tags=["droplet", "drop", "raindrop", "water", "rain", "wet", "drip", "weather", "liquid"],
            kind="prop", template="object_rigid", drawn="side", main="water", tier=1,
            aliases=["water drop", "drop of water", "raindrop"])
SIZE_H_CM = 40

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"R": 50, "tail": 1.85, "bulge": 0.16, "arc": 30, "SR": 15},
    "simple": {"R": 46, "tail": 2.0, "bulge": 0.0, "arc": 8, "SR": 14},
    "professional": {"R": 43, "tail": 2.3, "bulge": 0.1, "arc": 40, "SR": 12},
}
PUDDLE = (0.0, -13.0, 66.0, 13.0)
SPLASH = (((-52.0, -66.0), 0.85), ((-20.0, -100.0), 1.0), ((22.0, -96.0), 0.9), ((54.0, -62.0), 0.8))


def joints(P):
    return {"body": (0.0, -P["R"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def drop_outline(C, R, d, L, arc, bulge, tip_pts=6):
    """A teardrop: a round end (radius R about C) and a tip L behind it (against the travel direction d); the
    sides run tangent from the tip to the round end, curved out by ``bulge`` x R. Closed point list."""
    cx, cy = C
    ux, uy = d
    vx, vy = -uy, ux
    alpha = math.acos(min(0.99, R / L))

    def at(u, v):
        return (cx + ux * u + vx * v, cy + uy * u + vy * v)
    tip = (-L, 0.0)
    a0 = math.pi - alpha
    pts = [(R * math.cos(a0 - 2 * a0 * i / arc), R * math.sin(a0 - 2 * a0 * i / arc)) for i in range(arc + 1)]
    t1, t2 = pts[-1], pts[0]

    def side(p, q, n):
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        sx, sy = q[0] - p[0], q[1] - p[1]
        sl = math.hypot(sx, sy) or 1.0
        nx, ny = sy / sl, -sx / sl
        if nx * mx + ny * my < 0:
            nx, ny = -nx, -ny
        ctrl = (mx + nx * bulge * R, my + ny * bulge * R)
        return [((1 - s) ** 2 * p[0] + 2 * (1 - s) * s * ctrl[0] + s * s * q[0],
                 (1 - s) ** 2 * p[1] + 2 * (1 - s) * s * ctrl[1] + s * s * q[1])
                for s in (j / n for j in range(1, n))]
    local = pts + (side(t1, tip, tip_pts) if bulge else []) + [tip] + (side(tip, t2, tip_pts) if bulge else [])
    return [(round(at(u, v)[0], 2), round(at(u, v)[1], 2)) for u, v in local]


def main_drop(P, arc=None, bulge=None):
    R = P["R"]
    return (0.0, -R), R, drop_outline((0.0, -R), R, (0.0, 1.0), R * P["tail"], arc or P["arc"],
                                      P["bulge"] if bulge is None else bulge)


def splash_drops(P, tail):
    """Small drops leaping up and out of the puddle (round end up, tip trailing back towards the puddle)."""
    cx, cy = PUDDLE[0], PUDDLE[1]
    out = []
    for (x, y), k in SPLASH:
        dx, dy = x - cx, y - cy
        dl = math.hypot(dx, dy)
        R = P["SR"] * k
        out.append(((x, y), R, (dx / dl, dy / dl), R * tail))
    return out


def puddle_pts(n=40):
    cx, cy, rx, ry = PUDDLE
    return [(round(cx + rx * math.cos(2 * math.pi * i / n), 2), round(cy + ry * math.sin(2 * math.pi * i / n), 2))
            for i in range(n)]


def puddle_shade(inset_x, inset_y, depth):
    """The puddle's lower-right shade: a band along its lower rim (an inset ellipse arc), thickest lower right
    and tapering to nothing at both ends."""
    cx, cy, rx, ry = PUDDLE
    rx, ry = rx - inset_x, ry - inset_y
    ths = [math.radians(8 + 164 * i / 28) for i in range(29)]
    rim = [(cx + rx * math.cos(t), cy + ry * math.sin(t)) for t in ths]
    back = [(x, y - depth * math.sin(t) * (0.45 + 0.55 * math.cos(t - math.radians(30))))
            for (x, y), t in zip(rim, ths)]
    return [(round(x, 2), round(y, 2)) for x, y in rim + back[::-1]]


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    (cx, cy), R, out = main_drop(P)
    body.poly(soft(out, 8, count=40), "$water", smooth=True)
    k = R - 6.0
    r.poly(crescent(cx, cy, k, k, -15, 120, R * 0.36, n=22), "$water.shade", smooth=True, stroke="none")
    r.draw("splash")
    cx, cy, rx, ry = PUDDLE
    r.ellipse(cx, cy, rx, ry, "$water")
    for C, Rs, d, L in splash_drops(P, 1.7):
        r.poly(soft(drop_outline(C, Rs, d, L, 20, 0.16), 4, count=24), "$water", smooth=True)
    r.poly(puddle_shade(5.0, 4.0, 7.0), "$water.shade", stroke="none")
    r.draw()


def chord_shade(r, pts, C, R, off_k=0.38):
    cx, cy = C
    off = R * off_k
    lit, dark = chord_split(pts, (cx - R * 1.8 + off, cy + R * 1.8 + off), (cx + R * 1.8 + off, cy - R * 1.8 + off),
                            least=5)
    if dark:
        r.poly(dark, "$water.shade", stroke="none")


def draw_simple(r, J, P):
    body = part(r, J, "body")
    C, R, out = main_drop(P)
    body.poly(out, "$water")
    chord_shade(r, out, C, R)
    r.draw("splash")
    cx, cy, rx, ry = PUDDLE
    pud = puddle_pts(10)
    r.poly(pud, "$water")
    drops = []
    for Cs, Rs, d, L in splash_drops(P, 1.9):
        pts = drop_outline(Cs, Rs, d, L, 5, 0.0)
        r.poly(pts, "$water")
        drops.append(pts)
    lit, dark = chord_split(pud, (cx - rx, cy + 1.0), (cx + rx, cy + 1.0), least=4)
    if dark:
        r.poly(dark, "$water.shade", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    body = part(r, J, "body")
    (cx, cy), R, out = main_drop(P)
    body.poly(out, "$water")
    k = R - 2.5
    r.poly(crescent(cx, cy, k, k, -20, 120, R * 0.3, n=24), "$water.shade", stroke="none")
    k = R * 0.68
    r.poly(crescent(cx, cy, k, k, 192, 250, max(3.0, R * 0.14), n=14), "#ffffff", smooth=True, stroke="none")
    r.draw("splash")
    pcx, pcy, rx, ry = PUDDLE
    r.ellipse(pcx, pcy, rx, ry, "$water")
    for C, Rs, d, L in splash_drops(P, 2.1):
        r.poly(drop_outline(C, Rs, d, L, 24, 0.1), "$water")
    r.poly(puddle_shade(2.0, 1.5, 7.0), "$water.shade", stroke="none")
    r.poly(crescent(pcx, pcy, rx * 0.7, ry * 0.55, 200, 250, 3.2, n=12), "#ffffff", smooth=True, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"water": "#45adff", "line": "#0c3a66"},
    "simple": {"water": "#4fb0f0", "line": "#1d5e8e"},
    "professional": {"water": "#5a9fd4", "line": "#203f58"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one fat soft drop with a soft shade crescent",
        "simple": "one faceted drop with a straight-chord shade",
        "professional": "one slim long-tipped drop, shaded lower right, with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Droplet", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": SIZE_H_CM, "w": round(SIZE_H_CM * (x1 - x0) / (y1 - y0), 1)}, **META)
    body = r.data["parts"][0]
    sp = body["swaps"].pop("splash")
    body["swaps"]["none"] = {"shapes": []}
    r.data["parts"].append({"id": "splash", "joint": [0.0, 0.0], "parent": "body", "z": 1, "shapes": [],
                            "swaps": {"on": sp}})
    r.state("drop", {"body": {"swap": "plain"}, "splash": {"swap": "plain", "scale_x": 0.1, "scale_y": 0.1}})
    r.state("splash", {"body": {"swap": "none"}, "splash": {"swap": "on", "scale_x": 1.0, "scale_y": 1.0}})
    r.data["description"] = (f"{style.capitalize()} droplet: {LOOK[style]}, round end down, tip up. One piece: its "
                             "own motion drop drops it straight from above (float / drift move it too). "
                             "States drop (rest) and splash (a flat puddle with small drops leaping out grows from "
                             "the landing point: play it when the drop lands). No face, no ground shadow. Stage size h 40 cm: scale it in "
                             "the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "droplet"),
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
        sheet.save(os.path.join(a.out, f"droplet-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
