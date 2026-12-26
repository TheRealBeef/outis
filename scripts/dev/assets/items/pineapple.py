#!/usr/bin/env python3
""""pineapple" (a golden fruit with a diamond pattern under a crown of spiky leaves) in every style (rounded,
simple, professional) from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the fruit, on y 0) + prop (the front leaves of the crown, sways) + crown_back (the
  back leaves, in the shade tone, hangs off prop), the same in every style;
- ``PROPS``: per style the fruit radii and the crown fan (leaf count, angles, lengths, notch radius);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/pineapple.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/pineapple.py --style simple --save

Rounded = a plump egg with soft orange eye dots, one soft shade crescent and a chunky soft-tipped crown;
simple = a faceted 12-corner fruit cut by one straight chord shade, crisp diamond tiles, a straight-bladed
crown; professional = a real-ratio oval with a thin criss-cross lattice, a hard shade crescent, a white gloss
streak and long narrow pointed leaves.

Rig coords: y down, ground at y 0, x 0 under the fruit centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="pineapple", name="pineapple", emoji="1F34D", group="food_drink", subgroup="food-fruit",
            tags=["pineapple", "fruit", "food", "tropical", "ananas"], kind="food", template="object_rigid",
            drawn="side", main="fruit", tier=1, aliases=["ananas"])
HEIGHT_CM = 32

SKELETON = {"body": (None, 0), "prop": ("body", -1), "crown_back": ("prop", -2)}

PROPS = {
    "rounded": {"rx": 42, "ry": 54, "sink": 12, "base": 20, "notch": 32,
                "front": [(-46, 50), (-21, 66), (4, 74), (28, 64), (52, 48)],
                "back": [(-34, 62), (-9, 72), (16, 70), (40, 58)]},
    "simple": {"rx": 40, "ry": 55, "sink": 10, "base": 16, "notch": 21,
               "front": [(-50, 48), (-26, 64), (0, 74), (24, 64), (50, 48)],
               "back": [(-38, 58), (-13, 70), (12, 70), (37, 58)]},
    "professional": {"rx": 36, "ry": 58, "sink": 8, "base": 15, "notch": 19,
                     "front": [(-50, 48), (-28, 64), (-6, 78), (16, 72), (38, 58), (60, 42)],
                     "back": [(-40, 58), (-17, 72), (5, 80), (27, 68), (49, 52)]},
}

COLOURS = {
    "rounded": {"fruit": "#f0b040", "eye": "#d9782a", "leaf": "#5cc46a", "line": "#5a3a10"},
    "simple": {"fruit": "#ffd23f", "eye": "#e08a26", "leaf": "#5cc46a", "line": "#8a6414"},
    "professional": {"fruit": "#e2b843", "eye": "#a86f2c", "leaf": "#4e9a58", "line": "#5a4a1b"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    top = -2 * P["ry"]
    return {"body": (0, 0), "prop": (0, top + P["sink"]), "crown_back": (0, top + P["sink"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = "body" if pid == "body" else ("prop" if pid == "prop" else None)
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def ellipse_pts(cx, cy, rx, ry, n=48, a0=0.0):
    return [(cx + rx * math.cos(a0 + 2 * math.pi * i / n), cy + ry * math.sin(a0 + 2 * math.pi * i / n))
            for i in range(n)]


def _subdiv(pts, step):
    """Insert points so no edge is longer than step (smooth polys need even spacing)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) // step))
        out += [(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) for k in range(n)]
    return out


def crown(J, P, layer, curl=0.0, step=None):
    """The crown fan as one poly (leaves merged at notches): base left, leaf tips and notches, base right. Angles
    are degrees from straight up; curl bends each tip outward (degrees per leaf away from the middle)."""
    cx, cy = J["prop"]
    leaves = P[layer]
    pts = [(cx - P["base"], cy + P["sink"] * 0.6)]

    def at(ang, L):
        a = math.radians(ang - 90)
        return (cx + L * math.cos(a), cy + L * math.sin(a))
    for i, (ang, L) in enumerate(leaves):
        if i:
            pang = leaves[i - 1][0]
            pts.append(at((ang + pang) / 2, P["notch"]))
        else:
            pts.append(at(ang - 16, P["notch"] * 0.55))
        tip_ang = ang + curl * (ang / 30.0)
        pts.append(at(tip_ang, L))
    pts.append(at(leaves[-1][0] + 16, P["notch"] * 0.55))
    pts.append((cx + P["base"], cy + P["sink"] * 0.6))
    return _subdiv(pts, step) if step else pts


def clip_strip(poly, p, d, half):
    """The part of the convex poly within half px of the line through p along d (a lattice strip)."""
    nx, ny = -d[1], d[0]
    a1 = (p[0] + nx * half, p[1] + ny * half)
    a2 = (p[0] - nx * half, p[1] - ny * half)
    left, right = chord_split(poly, a1, (a1[0] + d[0], a1[1] + d[1]))
    keep = left if _inside(left, p) else right
    left, right = chord_split(keep, a2, (a2[0] + d[0], a2[1] + d[1]))
    return left if _inside(left, p) else right


def _inside(poly, p):
    return len(poly) >= 3 and _contains(poly, p)


def _contains(poly, p):
    x, y = p
    c = False
    for i in range(len(poly)):
        x1, y1 = poly[i - 1]
        x2, y2 = poly[i]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def lattice(P, dx, dy, margin, stagger=True):
    """Staggered grid of eye centres inside the fruit ellipse (margin px in from its rim)."""
    rx, ry = P["rx"] - margin, P["ry"] - margin
    out = []
    row = 0
    y = -P["ry"] - ry
    while y <= -P["ry"] + ry:
        off = dx / 2 if (stagger and row % 2) else 0.0
        x = -rx - dx + off
        while x <= rx + dx:
            if (x / rx) ** 2 + ((y + P["ry"]) / ry) ** 2 <= 1:
                out.append((x, y))
            x += dx
        y += dy
        row += 1
    return out


def draw_rounded(r, J, P):
    rx, ry = P["rx"], P["ry"]
    part(r, J, "body").ellipse(0, -ry, rx, ry, "$fruit")
    r.poly(crescent(0, -ry, rx - 4, ry - 4, -30, 120, 15), "$fruit.shade", smooth=True, stroke="none")
    for x, y in lattice(P, 22, 18, 11):
        r.ellipse(x, y, 4.6, 3.8, "$eye", stroke="none")
    part(r, J, "prop").poly(crown(J, P, "front", curl=4, step=8), "$leaf", smooth=True)
    part(r, J, "crown_back").poly(crown(J, P, "back", curl=4, step=8), "$leaf.shade", smooth=True)


def facets(P, inset=0.0):
    return ellipse_pts(0, -P["ry"], P["rx"] - inset, P["ry"] - inset, n=12, a0=math.radians(15))


def draw_simple(r, J, P):
    rx, ry = P["rx"], P["ry"]
    part(r, J, "body").poly(facets(P), "$fruit")
    _, dark = chord_split(facets(P, 1.5), (-rx * 0.35, -2), (rx * 1.05, -ry * 1.45), least=6)
    if dark:
        r.poly(dark, "$fruit.shade", stroke="none")
    for x, y in lattice(P, 20, 20, 11):
        s = 5.0
        r.poly([(x, y - s), (x + s * 0.9, y), (x, y + s), (x - s * 0.9, y)], "$eye", stroke="none")
    part(r, J, "prop").poly(crown(J, P, "front"), "$leaf")
    part(r, J, "crown_back").poly(crown(J, P, "back"), "$leaf.shade")


def draw_professional(r, J, P):
    rx, ry = P["rx"], P["ry"]
    cy = -ry
    part(r, J, "body").ellipse(0, cy, rx, ry, "$fruit")
    r.poly(crescent(0, cy, rx - 1.5, ry - 1.5, -40, 125, 12), "$fruit.shade", stroke="none")
    inner = ellipse_pts(0, cy, rx - 2.5, ry - 2.5, n=40)
    sp = 15.0
    for sgn in (1, -1):
        d = (math.cos(math.radians(55)), sgn * math.sin(math.radians(55)))
        nx, ny = -d[1], d[0]
        for k in range(-6, 7):
            p0 = (nx * sp * k, cy + ny * sp * k)
            p = next((q for q in ((p0[0] + d[0] * t, p0[1] + d[1] * t) for t in range(-150, 151, 2))
                      if _contains(inner, q)), None)
            if p is None:
                continue
            strip = clip_strip(inner, p, d, 0.8)
            if len(strip) >= 3 and max(abs(q[0] - p[0]) + abs(q[1] - p[1]) for q in strip) > 6:
                r.poly(strip, "$fruit.shade", stroke="none")
    a = math.radians(55)
    n1, n2 = (-math.sin(a), math.cos(a)), (math.sin(a), math.cos(a))
    det = n1[0] * n2[1] - n1[1] * n2[0]
    for i in range(-6, 7):
        for j in range(-6, 7):
            b1, b2 = sp * (i + 0.5), sp * (j + 0.5)
            x = (b1 * n2[1] - b2 * n1[1]) / det
            y = cy + (n1[0] * b2 - n2[0] * b1) / det
            if (x / (rx - 7)) ** 2 + ((y - cy) / (ry - 7)) ** 2 <= 1:
                r.poly([(x - 1.8, y - 2.2), (x + 1.8, y - 2.2), (x, y + 1.6)], "$eye", stroke="none")
    r.poly([(-rx * 0.62, cy - ry * 0.42), (-rx * 0.5, cy - ry * 0.56), (-rx * 0.42, cy - ry * 0.52),
            (-rx * 0.58, cy - ry * 0.12), (-rx * 0.7, cy - ry * 0.05)], "#ffffff", smooth=True, stroke="none")
    part(r, J, "prop").poly(crown(J, P, "front", curl=6), "$leaf")
    part(r, J, "crown_back").poly(crown(J, P, "back", curl=6), "$leaf.shade")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Pineapple", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    xs, ys = [], []
    for p in r.data["parts"]:
        for sh in p["shapes"]:
            if "points" in sh:
                xs += [q[0] for q in sh["points"]]
                ys += [q[1] for q in sh["points"]]
            elif sh["shape"] == "ellipse":
                xs += [sh["cx"] - sh["rx"], sh["cx"] + sh["rx"]]
                ys += [sh["cy"] - sh["ry"], sh["cy"] + sh["ry"]]
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round(HEIGHT_CM * (max(xs) - min(xs)) / -min(ys), 1)}
    r.asset(style=style, **meta)
    look = {"rounded": "plump egg with soft orange eye dots", "simple": "faceted cut-card fruit with diamond tiles",
            "professional": "real-ratio oval with a criss-cross lattice and a gloss streak"}[style]
    r.data["description"] = (f"{style.capitalize()} pineapple, side view: {look}, under a crown of spiky green "
                             "leaves (the crown sways).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "pineapple"),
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
        sheet.save(os.path.join(a.out, f"pineapple-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
