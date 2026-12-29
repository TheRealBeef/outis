#!/usr/bin/env python3
"""Statue of Liberty in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: the stone pedestal) -> statue (robe) -> arm (raised) -> torch -> prop (flame),
  crown (rays, behind the head), head, tablet, glow (lit state only);
- ``PROPS``: proportions per style (pedestal, robe, head, rays, arm, torch, tablet);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (unlit, lit).

    python scripts/dev/assets/items/statue_of_liberty.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/statue_of_liberty.py --style simple --save

Scenery: it stays put. The figure faces the viewer: her right (torch) arm is on the viewer's left. Rig coords: y down,
ground at y 0, x 0 under the pedestal's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="statue_of_liberty", name="Statue of Liberty", emoji="1F5FD", group="travel_places",
            subgroup="place-building", kind="place", template="object_rigid", drawn="side", main="copper", tier=2,
            tags=["statue", "liberty", "monument", "landmark", "new york", "torch", "travel", "place"],
            aliases=["Lady Liberty", "liberty statue"])

# part id: (parent, z, std); the robe stands behind the pedestal's top edge, its footing reaches down inside it
SKELETON = {"body": (None, 0, "body"), "statue": ("body", -1, None), "arm": ("statue", -2, None),
            "torch": ("arm", 3, None), "prop": ("torch", 2, "prop"), "crown": ("statue", 3, None),
            "head": ("statue", 4, None), "tablet": ("statue", 5, None)}

# ped = pedestal top y; sh = shoulder y; hc / hr = head centre / radii; rays (count, first angle, last angle, inner,
# outer radius); arm = shoulder point, hand point, half widths; fl = flame height, width
PROPS = {
    "rounded": {"ped": -40, "sh": -112, "hc": (9, -132), "hr": (18.5, 18.5), "rays": (5, 217, 323, 16, 41),
                "arm": ((-14, -96), (-60, -143), 8), "torch": (-62, -157), "fl": (36, 25)},
    "simple": {"ped": -44, "sh": -118, "hc": (5, -135), "hr": (15, 17), "rays": (7, 205, 335, 14, 40),
               "arm": ((-13, -106), (-47, -152), 7), "torch": (-49, -164), "fl": (32, 20)},
    "professional": {"ped": -68, "sh": -139, "hc": (2, -153), "hr": (7.6, 9.8), "rays": (7, 200, 340, 7, 25),
                     "arm": ((-10, -131), (-27, -176), 4.4), "torch": (-28, -184), "fl": (18, 11)},
}
SIZE_H = 9300  # cm: ground to torch tip, pedestal included


def joints(P):
    a, _h, _w = P["arm"]
    tx, ty = P["torch"]
    return {"body": (0, 0), "statue": (0, P["ped"]), "arm": a, "torch": (tx, ty + 8), "prop": (tx, ty),
            "crown": P["hc"], "head": (P["hc"][0], P["hc"][1] + P["hr"][1]), "tablet": (16, P["sh"] + 18)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def polar(c, rad, deg):
    t = math.radians(deg)
    return (round(c[0] + rad * math.cos(t), 2), round(c[1] + rad * math.sin(t), 2))


def ray_centres(P):
    n, a0, a1, _i, _o = P["rays"]
    return [a0 + (a1 - a0) * k / (n - 1) for k in range(n)]


def spin(pts, c, deg):
    """Points turned by deg about c."""
    t = math.radians(deg)
    return [(c[0] + (x - c[0]) * math.cos(t) - (y - c[1]) * math.sin(t),
             c[1] + (x - c[0]) * math.sin(t) + (y - c[1]) * math.cos(t)) for x, y in pts]


def footing(r, P, half, depth):
    """The robe's hidden foot inside the pedestal: a squash of the pedestal never opens a gap under the hem."""
    r.poly(even(fillet([(-half, P["ped"] - 6), (half, P["ped"] - 6), (half, P["ped"] + depth),
                        (-half, P["ped"] + depth)], 2), 3), "$copper", stroke="none")


def draw_rounded(r, J, P):
    ped, sh, (hx, hy), (rx, ry) = P["ped"], P["sh"], P["hc"], P["hr"]
    part(r, J, "body")
    hull = [(-46, 0), (-46, -15), (-37, -17), (-34, ped + 14), (-40, ped + 12), (-40, ped), (40, ped),
            (40, ped + 12), (34, ped + 14), (37, -17), (46, -15), (46, 0)]
    r.poly(even(fillet(hull, 5), 3), "$stone", smooth=True)
    part(r, J, "arm")
    a, h, w = P["arm"]
    r.capsule(a, h, w, fill="$copper")
    part(r, J, "torch")
    tx, ty = P["torch"]
    r.poly(soft([(tx - 12, ty - 3), (tx + 12, ty - 3), (tx + 7, ty + 8), (tx + 6, ty + 20), (tx - 5, ty + 20),
                 (tx - 7, ty + 8)], 4, 40), "$copper", smooth=True)
    part(r, J, "prop")
    fh, fw = P["fl"]
    flame(r, tx, ty, fh, fw)
    part(r, J, "crown")
    n, _a0, _a1, ri, ro = P["rays"]
    for deg in ray_centres(P):
        r.capsule(polar((hx, hy), ri, deg), polar((hx, hy), ro - 4, deg), 4, fill="$copper")
    part(r, J, "statue")
    robe = [(-18, sh + 3), (0, sh - 3), (22, sh + 1), (34, sh + 16), (41, sh + 38), (31, sh + 46), (36, ped + 3),
            (-34, ped + 3), (-29, ped - 22), (-23, sh + 24)]
    r.poly(soft(robe, 9, 70), "$copper", smooth=True)
    footing(r, P, 24, 24)
    r.poly(soft([(5, sh + 41), (30, sh + 41), (31, ped - 2), (12, ped - 2)], 4, 50), "$copper.shade", smooth=True,
           stroke="none")
    r.poly(soft([(-15, sh + 36), (-8, sh + 36), (-10, ped - 3), (-19, ped - 3)], 3, 30), "$copper.shade",
           smooth=True, stroke="none")
    part(r, J, "head")
    r.ellipse(hx, hy, rx, ry, "$copper")
    r.poly(even([polar((hx, hy - 1), 15.5, 195 + 150 * k / 12) for k in range(13)]
                + [polar((hx, hy + 5), 14.5, 330 - 120 * k / 12) for k in range(13)], 2), "$copper.shade",
           smooth=True, stroke="none")
    for s in (-1, 1):
        r.ellipse(hx + s * 6.5, hy + 2, 2.6, 3.4, "$carve", stroke="none")
    smile = [polar((hx, hy + 6), 6, 180 * k / 10) for k in range(11)]
    r.poly(even(fillet([(x, hy + 7 + (y - hy - 6) * 0.9) for x, y in smile], 0.8), 1), "$carve", stroke="none")
    part(r, J, "tablet")
    c = (20, sh + 22)
    r.poly(soft(spin([(7, sh + 2), (32, sh + 2), (32, sh + 40), (7, sh + 40)], c, 12), 5, 48), "$slab", smooth=True)
    r.capsule((33, sh + 37), (9, sh + 37), 6.5, fill="$copper")


def draw_simple(r, J, P):
    ped, sh, (hx, hy), (rx, ry) = P["ped"], P["sh"], P["hc"], P["hr"]
    part(r, J, "body")
    r.poly([(-46, 0), (-46, -11), (-37, -11), (-32, ped + 11), (-37, ped + 11), (-37, ped), (37, ped),
            (37, ped + 11), (32, ped + 11), (37, -11), (46, -11), (46, 0)], "$stone")
    r.poly([(10, ped + 11), (31, ped + 11), (36, -11), (45, -11), (45, -1), (22, -1)], "$stone.shade", stroke="none")
    part(r, J, "arm")
    (ax, ay), (bx, by), w = P["arm"]
    r.poly([(ax - w - 3, ay + 6), (bx - w + 1, by), (bx + w - 1, by), (ax + w + 6, ay)], "$copper")
    part(r, J, "torch")
    tx, ty = P["torch"]
    r.poly([(tx - 11, ty - 3), (tx + 11, ty - 3), (tx + 8, ty + 5), (tx + 4, ty + 7), (tx + 4, ty + 20),
            (tx - 4, ty + 20), (tx - 4, ty + 7), (tx - 8, ty + 5)], "$copper")
    r.poly([(tx + 2, ty - 2), (tx + 10, ty - 2), (tx + 7, ty + 4), (tx + 2, ty + 6)], "$copper.shade", stroke="none")
    part(r, J, "prop")
    fh, fw = P["fl"]
    flame(r, tx, ty, fh, fw, crisp=True)
    part(r, J, "crown")
    n, _a0, _a1, ri, ro = P["rays"]
    star = []
    for deg in ray_centres(P):
        star += [polar((hx, hy), ri + 5, deg - 9), polar((hx, hy), ro, deg - 1.5), polar((hx, hy), ro, deg + 1.5),
                 polar((hx, hy), ri + 5, deg + 9)]
    r.poly(star + [(hx + 10, hy), (hx - 10, hy)], "$copper")
    part(r, J, "statue")
    robe = [(-16, sh + 2), (-5, sh - 3), (13, sh - 3), (25, sh + 3), (36, sh + 36), (31, sh + 43), (26, sh + 43),
            (32, ped + 2), (-31, ped + 2), (-21, sh + 26)]
    r.poly(robe, "$copper")
    footing(r, P, 23, 26)
    r.poly([(6, sh + 38), (30, sh + 41), (27, sh + 47), (6, sh + 44)], "$copper.shade", stroke="none")
    skirt = [(-18, sh + 43), (26, sh + 43), (31.5, ped + 1), (-30, ped + 1)]
    lit, dark = shade_split(skirt, (6, ped + 2), (20, sh + 42), least=4)
    r.poly(dark, "$copper.shade", stroke="none")
    r.poly([(-13, sh + 32), (-7, sh + 30), (-10, ped - 1), (-19, ped - 1)], "$copper.shade", stroke="none")
    part(r, J, "head")
    face = [(hx - 9, hy - ry), (hx + 9, hy - ry), (hx + rx, hy - 6), (hx + rx - 1, hy + 7), (hx + 6, hy + ry),
            (hx - 6, hy + ry), (hx - rx + 1, hy + 7), (hx - rx, hy - 6)]
    r.poly(face, "$copper")
    r.poly([(hx - 12.5, hy - 9), (hx + 12.5, hy - 9), (hx + 13.5, hy - 4), (hx - 13.5, hy - 4)], "$copper.shade",
           stroke="none")
    for s in (-1, 1):
        r.ellipse(hx + s * 6.4, hy - 0.5, 2.5, 2.5, "$carve", stroke="none")
    r.poly([(hx - 1.6, hy - 4), (hx + 1.6, hy - 4), (hx + 3.4, hy + 5.5), (hx - 1.6, hy + 5.5)], "$copper.shade", stroke="none")
    r.poly([(hx - 5, hy + 8), (hx + 5, hy + 8), (hx + 3, hy + 13), (hx - 3, hy + 13)], "$copper.shade", stroke="none")
    part(r, J, "tablet")
    c = (18, sh + 21)
    r.poly(spin([(7, sh + 2), (29, sh + 2), (29, sh + 39), (7, sh + 39)], c, 12), "$slab")
    r.poly([(35, sh + 34), (31, sh + 43), (8, sh + 40), (4, sh + 36), (8, sh + 31), (30, sh + 31)], "$copper")


def draw_professional(r, J, P):
    ped, sh, (hx, hy), (rx, ry) = P["ped"], P["sh"], P["hc"], P["hr"]
    part(r, J, "body")
    r.poly([(-40, 0), (-40, -9), (40, -9), (40, 0)], "$stone")
    r.poly([(-31, -9), (-31, -17), (31, -17), (31, -9)], "$stone")
    r.poly([(-25, -17), (-20.5, ped + 8), (20.5, ped + 8), (25, -17)], "$stone")
    r.poly([(-24, ped + 8), (-24, ped + 3), (-21, ped + 3), (-21, ped), (21, ped), (21, ped + 3), (24, ped + 3),
            (24, ped + 8)], "$stone")
    r.poly([(13, ped + 9), (20, ped + 9), (24.2, -17.6), (15, -17.6)], "$stone.shade", stroke="none")
    r.poly([(-40, -3.5), (40, -3.5), (40, -0.5), (-40, -0.5)], "$stone.shade", stroke="none")
    for x in (-10.5, -2.5, 5.5):
        r.rect(x, ped + 18, 5, 20, "$recess", stroke="none")
    part(r, J, "arm")
    (ax, ay), (bx, by), w = P["arm"]
    r.poly(soft([(ax - 4, ay + 8), (bx - 5.4, by + 18), (bx - 2.6, by + 2), (bx + 2.4, by + 2), (bx + 4.4, by + 20),
                 (ax + 6, ay - 2), (ax + 8, ay + 8)], 2, 48), "$copper", smooth=True)
    r.poly(soft([(bx + 1.2, by + 6), (bx + 2.2, by + 6), (bx + 3.6, by + 20), (ax + 4, ay - 2), (ax, ay)], 0.6, 32),
           "$copper.shade", smooth=True, stroke="none")
    part(r, J, "torch")
    tx, ty = P["torch"]
    r.poly([(tx - 6, ty - 1.5), (tx + 6, ty - 1.5), (tx + 5, ty + 2), (tx + 2.4, ty + 4), (tx + 1.6, ty + 15),
            (tx - 1.6, ty + 15), (tx - 2.4, ty + 4), (tx - 5, ty + 2)], "$copper")
    r.ellipse(bx + 0.2, by + 1.6, 3.6, 3.2, "$copper")
    part(r, J, "prop")
    fh, fw = P["fl"]
    flame(r, tx, ty, fh, fw)
    part(r, J, "crown")
    n, _a0, _a1, ri, ro = P["rays"]
    star = []
    for deg in ray_centres(P):
        star += [polar((hx, hy - 2), ri + 3.5, deg - 11), polar((hx, hy - 2), ro, deg - 2.4),
                 polar((hx, hy - 2), ro, deg + 2.4), polar((hx, hy - 2), ri + 3.5, deg + 11)]
    r.poly(star + [(hx + 5, hy), (hx - 5, hy)], "$copper")
    part(r, J, "statue")
    robe = [(-12, sh + 4), (-4, sh), (-3, sh - 5), (6.5, sh - 5), (7.5, sh), (15, sh + 3), (21, sh + 16),
            (24, sh + 29), (18, sh + 34), (22, ped + 0.5), (-21, ped + 0.5), (-15.5, sh + 34), (-14, sh + 16)]
    r.poly(even(fillet(robe, [3, 2, 1, 1, 2, 3, 6, 3, 2, 1, 1, 8, 4]), 1.5), "$copper")
    footing(r, P, 15, 26)
    # folds of the robe and the cloak's diagonal edge: thin shade creases
    for pts in ([(-10.5, sh + 38), (-8.2, sh + 37), (-12, ped - 0.5), (-16.5, ped - 0.5)],
                [(-3, sh + 38), (-1, sh + 38), (-1.4, ped - 0.5), (-5.6, ped - 0.5)],
                [(4.4, sh + 36), (6.4, sh + 36), (8, ped - 0.5), (3.8, ped - 0.5)],
                [(11, sh + 35), (17.4, sh + 35), (21.2, ped - 0.5), (13, ped - 0.5)],
                [(-13, sh + 30), (7, sh + 10), (8.4, sh + 13), (-13.4, sh + 35)],
                [(-3.4, sh - 0.5), (7, sh - 0.5), (3.6, sh + 4.4), (0, sh + 4.4)]):
        r.poly(pts, "$copper.shade", stroke="none")
    r.poly([(-11, sh + 9), (-8.6, sh + 6), (-9.6, sh + 22), (-12, sh + 24)], "$copper.light", stroke="none")
    part(r, J, "head")
    r.poly(soft([(hx - rx - 1, hy - 5), (hx - 4, hy - ry - 0.5), (hx + 4, hy - ry - 0.5), (hx + rx + 1, hy - 5),
                 (hx + rx + 1.4, hy + 4), (hx + 4, hy + 7), (hx, hy + ry), (hx - 4, hy + 7), (hx - rx - 1.4, hy + 4)],
                2.4, 48), "$copper", smooth=True)
    r.poly([(hx - 7.6, hy - 6.4), (hx + 7.6, hy - 6.4), (hx + 7.8, hy - 3.6), (hx - 7.8, hy - 3.6)], "$copper.shade",
           stroke="none")
    r.poly(soft([(hx + 5.4, hy - 3), (hx + 8, hy - 3), (hx + 8, hy + 4), (hx + 2, hy + 9), (hx + 5, hy + 4)],
                0.8, 24), "$copper.shade", smooth=True, stroke="none")
    for s in (-1, 1):
        r.ellipse(hx + s * 3.2, hy - 0.2, 1.8, 1.25, "$carve", stroke="none")
    r.ellipse(hx, hy + 5.2, 2.5, 1.25, "$carve", stroke="none")
    part(r, J, "tablet")
    c = (13, sh + 16)
    r.poly(spin([(6, sh + 3), (19, sh + 3), (19, sh + 29), (6, sh + 29)], c, 11), "$slab")
    r.poly(spin([(16, sh + 3.6), (18.6, sh + 3.6), (18.6, sh + 28.4), (16, sh + 28.4)], c, 11), "$slab.shade",
           stroke="none")
    r.poly(soft([(23.4, sh + 25), (21, sh + 33), (6, sh + 31), (3, sh + 28.4), (6, sh + 25), (18, sh + 25)], 2, 40),
           "$copper", smooth=True)


def flame(r, x, y, h, w, crisp=False):
    """Torch flame over the cup rim at (x, y): the gold flame and its light core."""
    if crisp:
        out = [(x - w * 0.34, y - 1), (x - w * 0.5, y - h * 0.34), (x - w * 0.28, y - h * 0.68), (x + w * 0.08, y - h),
               (x + w * 0.2, y - h * 0.7), (x + w * 0.5, y - h * 0.38), (x + w * 0.34, y - 1)]
        core = [(x - w * 0.18, y - 3), (x - w * 0.24, y - h * 0.26), (x + w * 0.04, y - h * 0.56),
                (x + w * 0.24, y - h * 0.26), (x + w * 0.18, y - 3)]
        r.poly(out, "$flame")
        r.poly(core, "$core", stroke="none")
        return
    out = [(x - w * 0.36, y), (x - w * 0.52, y - h * 0.32), (x - w * 0.24, y - h * 0.66), (x + w * 0.06, y - h * 1.04),
           (x + w * 0.24, y - h * 0.66), (x + w * 0.52, y - h * 0.34), (x + w * 0.36, y)]
    core = [(x - w * 0.2, y - h * 0.07), (x - w * 0.26, y - h * 0.26), (x + w * 0.03, y - h * 0.6),
            (x + w * 0.26, y - h * 0.26), (x + w * 0.2, y - h * 0.07)]
    r.poly(soft(out, w * 0.16, 40), "$flame", smooth=True)
    r.poly(soft(core, w * 0.1, 28), "$core", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"copper": "#45cb94", "slab": "#aef2d3", "stone": "#e3c58f", "flame": "#ffb020", "core": "#fff0a0",
                "carve": "#14503f", "line": "#14503f"},
    "simple": {"copper": "#4fc494", "slab": "#aeeacf", "stone": "#dcc295", "flame": "#ffb52e", "core": "#ffee9e",
               "carve": "#1c5a48", "line": "#28705b"},
    "professional": {"copper": "#74b898", "slab": "#a9d6c1", "stone": "#cdbd9f", "recess": "#8d7f66",
                     "flame": "#e2b843", "core": "#f8efdc", "carve": "#2f5f52", "line": "#2c574b"},
}
GLOW = {"rounded": "#ffd23f", "simple": "#ffd23f", "professional": "#f0cf6a"}
GLOW_RAYS = {"rounded": 0, "simple": 0, "professional": 0}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy figure with a big round head and fat pill rays",
        "simple": "crisp cut-card blocks, a faceted head and seven straight rays",
        "professional": "clean clipart at real ratios, a draped robe with folds on a tall stepped pedestal"}


def build(style: str) -> Rig:
    """One style of the statue: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Statue of Liberty", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, _y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": SIZE_H, "w": round((x1 - x0) * SIZE_H / -y0)}, **META)
    r.view("side", {})
    r.state("unlit", {"prop": {"swap": "plain"}})
    r.state("lit", {"prop": {"swap": "plain"}})
    tx, ty = P["torch"]
    r.glow((tx, ty - P["fl"][0] * 0.42), P["fl"][1] * 1.25, GLOW[style], states=("lit",), rays=GLOW_RAYS[style],
           parent="body", z=-5)
    r.data["description"] = (
        f"{style.capitalize()} Statue of Liberty (large scenery, 93 m with its pedestal), facing the viewer: a green "
        f"copper robed figure with a rayed crown, the torch raised on the viewer's left, a tablet in the other arm, on "
        f"a sand stone pedestal; states unlit (rest: gold flame, no light) and lit (the torch glows, for night; "
        f"flicker wavers it); it stays put; {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "statue_of_liberty"),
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
        sheet.save(os.path.join(a.out, f"statue_of_liberty-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
