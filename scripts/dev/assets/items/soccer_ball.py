#!/usr/bin/env python3
"""Soccer ball in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the ball's centre: spin rolls it in place), panels (the patches, turn with the
  ball), shade (steady: the light stays top left while it rolls) and, professional only, gloss (steady);
- ``PROPS``: proportions per style (radius, centre patch size, rim patch squash, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the hold hint (grip at the centre, in the hand).

    python scripts/dev/assets/items/soccer_ball.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/soccer_ball.py --style simple --save

Styles differ by shape language: rounded = one soft white disc, soft-cornered charcoal patches, a soft lower-right
shade crescent, no gloss, no seams; simple = a 14-facet disc with sharp pentagon patches and one straight-chord
shade; professional = a true circle with stroked patches (the renderer edges them), thin grey seams between the
hexagon panels, a hard shade crescent and a light gloss streak on the top-left patch.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, crescent, ellipse_points, even, fillet, shade_split, thick  # noqa: E402

META = dict(id="soccer_ball", name="soccer ball", emoji="26BD", group="activities", subgroup="sport",
            tags=["soccer", "football", "ball", "sport", "kick", "game"], kind="object", template="object_rigid",
            drawn="side", main="ball", tier=1, aliases=["football"])
SIZE = {"h": 22.0, "w": 22.0}

SKELETON = {"body": (None, 0, "body", None), "shade": ("body", 1, None, True), "panels": ("body", 2, None, None),
            "gloss": ("body", 3, None, True)}

PROPS = {
    "rounded": {"R": 70, "pent": 0.33, "rim": 0.9, "rim_r": 0.34, "squash": 0.72, "tilt": -8, "corner": 5},
    "simple": {"R": 70, "pent": 0.32, "rim": 0.9, "rim_r": 0.33, "squash": 0.72, "tilt": -8, "n": 14},
    "professional": {"R": 72, "pent": 0.29, "rim": 0.87, "rim_r": 0.3, "squash": 0.74, "tilt": -8, "seam": 1.8},
}


def joints(P):
    c = (0, -P["R"])
    return {"body": c, "shade": c, "panels": c, "gloss": c}


def part(r, J, pid):
    parent, z, std, steady = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, steady=steady)


def pentagon(cx, cy, rad, rot):
    """Five corners round (cx, cy), the first at angle rot (degrees, 0 = right, 90 = down)."""
    return [(cx + rad * math.cos(math.radians(rot + 72 * i)), cy + rad * math.sin(math.radians(rot + 72 * i)))
            for i in range(5)]


def layout(P):
    """Centre patch + the five rim patches (each pointing in to the centre, squashed along its radius) + the seams
    (centre corner -> rim patch tip; the hexagon side between two rim patches)."""
    R = P["R"]
    cy = -R
    t = P["tilt"] - 90
    centre = pentagon(0, cy, R * P["pent"], t)
    rims, tips = [], []
    for i in range(5):
        a = math.radians(t + 72 * i)
        d = R * P["rim"]
        ox, oy = d * math.cos(a), cy + d * math.sin(a)
        ux, uy = math.cos(a), math.sin(a)
        vx, vy = -uy, ux
        pts = []
        for k in range(5):
            b = math.radians(180 + 72 * k)
            u, v = R * P["rim_r"] * math.cos(b) * P["squash"], R * P["rim_r"] * math.sin(b)
            pts.append((ox + u * ux + v * vx, oy + u * uy + v * vy))
        rims.append(pts)
        tips.append(pts[0])
    seams = [[centre[i], tips[i]] for i in range(5)]
    for i in range(5):
        seams.append([rims[i][1], rims[(i + 1) % 5][4]])
    return centre, rims, seams


def draw_rounded(r, J, P):
    R = P["R"]
    cy = -R
    centre, rims, _ = layout(P)
    win = ellipse_points(0, cy, R - 4, R - 4, 48)
    part(r, J, "body")
    r.ellipse(0, cy, R, R, "$ball")
    part(r, J, "shade")
    r.poly(crescent(0, cy, R - 3, R - 3, -20, 115, 15), "$ball.shade", smooth=True, stroke="none")
    part(r, J, "panels")
    r.poly(even(fillet(centre, P["corner"]), 3), "$patch", smooth=True, stroke="none")
    for pts in rims:
        pc = clip(pts, win)
        if pc:
            r.poly(fillet(pc, 3), "$patch", stroke="none")
    part(r, J, "gloss")


def draw_simple(r, J, P):
    R, n = P["R"], P["n"]
    cy = -R
    centre, rims, _ = layout(P)
    hull = ellipse_points(0, cy, R, R, n)
    inner = ellipse_points(0, cy, R * 0.95, R * 0.95, n)
    part(r, J, "body")
    r.poly(hull, "$ball")
    part(r, J, "shade")
    _, dark = shade_split(inner, (-R, cy + R * 0.72), (R, cy + R * 0.02), least=6)
    r.poly(dark, "$ball.shade", stroke="none")
    part(r, J, "panels")
    r.poly(centre, "$patch", stroke="none")
    for pts in rims:
        pc = clip(pts, inner)
        if pc:
            r.poly(pc, "$patch", stroke="none")
    part(r, J, "gloss")


def draw_professional(r, J, P):
    R = P["R"]
    cy = -R
    centre, rims, seams = layout(P)
    win = ellipse_points(0, cy, R - 2.5, R - 2.5, 64)
    part(r, J, "body")
    r.ellipse(0, cy, R, R, "$ball")
    part(r, J, "shade")
    r.poly(crescent(0, cy, R - 2, R - 2, -25, 120, 17), "$ball.shade", smooth=True, stroke="none")
    part(r, J, "panels")
    for s in seams:
        pc = clip(thick(s, P["seam"], cap="butt"), win)
        if pc:
            r.poly(pc, "$seam", stroke="none")
    r.poly(centre, "$patch")
    for pts in rims:
        pc = clip(pts, win)
        if pc:
            r.poly(pc, "$patch")
    part(r, J, "gloss")
    r.ellipse(-R * 0.5, cy - R * 0.5, 5, 16, "$ball.light", rotate=45, stroke="none")


COLOURS = {
    "rounded": {"ball": "#fbfaf6", "patch": "#3b3f47", "line": "#2b2f36"},
    "simple": {"ball": "#f6f6f3", "patch": "#454a53", "line": "#3a3f47"},
    "professional": {"ball": "#e6e8eb", "patch": "#555a63", "seam": "#a9adb3", "line": "#30343a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft white ball with soft charcoal patches and a soft shade crescent",
        "simple": "14-facet white ball with sharp pentagon patches and a straight-chord shade",
        "professional": "white ball with pentagon patches, thin panel seams, a hard shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Soccer ball", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.ground()
    r.wear("hand_r", "centre", fit="held", spot=(0, -P["R"]))
    r.data["description"] = (f"{style.capitalize()} classic soccer ball (football), white panels with black "
                             f"pentagon patches: {LOOK[style]}. Spin rolls it in place (patches turn, the light "
                             f"stays top left). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "soccer_ball"),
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
        sheet.save(os.path.join(a.out, f"soccer_ball-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
