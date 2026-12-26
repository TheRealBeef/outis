#!/usr/bin/env python3
"""Star in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole five-pointed star standing on its two lower points at y 0), the same in
  every style; the built-in ``pulse`` (its default motion) grows it about the drawing centre;
- ``PROPS``: proportions per style (outer reach, inner / outer ratio, tip / notch fillets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/star.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/star.py --style simple --save

Styles differ by shape language: rounded = a puffy toy star (fat arms, big soft tips and notches), bright yellow,
thick deep ink, flat (no shade, no gloss); simple = a crisp cut-card star (straight sides, small tip
corners) with one straight chord cutting off its lower right in a hard shade; professional = a slim real-ratio
star, bevelled: each arm split along its ridge, the halves facing away from the light in the shade tone, a white
gloss streak on the upper-left arm.
No face (the emoji's star has none). Sky things have no real size: size_cm is the nominal sky-prop size (h 60).

Rig coords: y down, the two lower tips on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="star", name="star", emoji="2B50", group="travel_places", subgroup="sky & weather",
            tags=["star", "sky", "night", "favourite", "rating", "award", "gold star"], kind="prop",
            template="object_rigid", size_cm={"h": 60, "w": 63}, drawn="side", main="star", tier=1,
            aliases=["white medium star", "gold star"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"R": 70, "k": 0.52, "tip": 13, "notch": 7},
    "simple": {"R": 70, "k": 0.47, "tip": 3.5, "notch": 0},
    "professional": {"R": 70, "k": 0.40, "tip": 1.5, "notch": 0},
}


def centre(P):
    """The star's centre: the lower tips (90 +- 36 degrees, y down) on y 0 after the tip fillet."""
    low = (P["R"] - fillet_drop(P)) * math.sin(math.radians(54))
    return 0.0, -low


def fillet_drop(P):
    """How far a filleted tip falls short of the sharp tip along its axis."""
    pts = corners(P, (0.0, 0.0))
    a, b, c = pts[-1], pts[0], pts[1]
    ang = _corner_angle(a, b, c)
    rf = P["tip"]
    if rf <= 0:
        return 0.0
    return rf / math.sin(ang / 2) - rf


def joints(P):
    return {"body": centre(P)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def corners(P, C):
    """Ten corners (tip, notch, tip ...), tip 0 straight up, clockwise (y down)."""
    cx, cy = C
    out = []
    for i in range(10):
        a = math.radians(-90 + 36 * i)
        rr = P["R"] if i % 2 == 0 else P["R"] * P["k"]
        out.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return out


def _corner_angle(a, b, c):
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    d = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
    return math.acos(max(-1.0, min(1.0, d)))


def filleted(pts, radii, steps=7):
    """Polygon with each corner rounded by its radius (0 = sharp): arc points, no smoothing needed."""
    out = []
    n = len(pts)
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        rf = radii[i]
        if rf <= 0:
            out.append(b)
            continue
        ang = _corner_angle(a, b, c)
        t = rf / math.tan(ang / 2)
        u1 = ((a[0] - b[0]) / math.dist(a, b), (a[1] - b[1]) / math.dist(a, b))
        u2 = ((c[0] - b[0]) / math.dist(c, b), (c[1] - b[1]) / math.dist(c, b))
        p1 = (b[0] + u1[0] * t, b[1] + u1[1] * t)
        p2 = (b[0] + u2[0] * t, b[1] + u2[1] * t)
        bis = (u1[0] + u2[0], u1[1] + u2[1])
        bl = math.hypot(*bis)
        h = rf / math.sin(ang / 2)
        o = (b[0] + bis[0] / bl * h, b[1] + bis[1] / bl * h)
        a1 = math.atan2(p1[1] - o[1], p1[0] - o[0])
        a2 = math.atan2(p2[1] - o[1], p2[0] - o[0])
        da = a2 - a1
        while da > math.pi:
            da -= 2 * math.pi
        while da < -math.pi:
            da += 2 * math.pi
        for s in range(steps + 1):
            q = a1 + da * s / steps
            out.append((o[0] + rf * math.cos(q), o[1] + rf * math.sin(q)))
    return [(round(x, 2), round(y, 2)) for x, y in out]


def star_outline(P, C, scale=1.0):
    Q = dict(P, R=P["R"] * scale, tip=P["tip"] * scale, notch=P["notch"] * scale)
    pts = corners(Q, C)
    return filleted(pts, [Q["tip"] if i % 2 == 0 else Q["notch"] for i in range(10)])


def draw_rounded(r, J, P):
    C = J["body"]
    part(r, J, "body").poly(star_outline(P, C), "$star", smooth=True)


def draw_simple(r, J, P):
    C = J["body"]
    outline = star_outline(P, C)
    part(r, J, "body").poly(outline, "$star")
    lit, dark = chord_split(outline, (C[0] - 40, C[1] + 40), (C[0] + 60, C[1] - 18), least=6)
    if dark:
        r.poly(dark, "$star.shade", stroke="none")


def draw_professional(r, J, P):
    C = J["body"]
    cx, cy = C
    pts = corners(P, C)
    part(r, J, "body").poly(star_outline(P, C), "$star")
    light = (-math.cos(math.radians(45)), -math.sin(math.radians(45)))
    for i in range(10):
        a, b = pts[i], pts[(i + 1) % 10]
        nx, ny = (b[1] - a[1]), -(b[0] - a[0])
        nl = math.hypot(nx, ny)
        lit = (nx * light[0] + ny * light[1]) / nl
        if lit < -0.05:
            ins = [(cx + (x - cx) * 0.97, cy + (y - cy) * 0.97) for x, y in (a, b)]
            r.poly([(cx, cy), *ins], "$star.shade", stroke="none")
    tip = pts[8]
    ax, ay = cx + (tip[0] - cx) * 0.38, cy + (tip[1] - cy) * 0.38
    bx, by = cx + (tip[0] - cx) * 0.78, cy + (tip[1] - cy) * 0.78
    ux, uy = (bx - ax), (by - ay)
    ul = math.hypot(ux, uy)
    px, py = uy / ul, -ux / ul
    off = 1.5
    g = [(ax + px * off, ay + py * off), (ax + ux * 0.5 + px * (off + 3.2), ay + uy * 0.5 + py * (off + 3.2)),
         (bx + px * off * 0.6, by + py * off * 0.6), (ax + ux * 0.5 + px * (off - 0.6), ay + uy * 0.5 + py * (off - 0.6))]
    r.poly(g, "#ffffff", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"star": "#ffd23f", "line": "#5a3a10"},
    "simple": {"star": "#ffd23f", "line": "#94620f"},
    "professional": {"star": "#e2b843", "line": "#5f4614"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "puffy toy star with fat soft-tipped arms", "simple": "crisp cut-card star with a straight-chord shade",
        "professional": "slim bevelled star with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Star", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} star: {LOOK[style]}. One piece (pulse / spin / float move it). "
                             "No face. Sky prop at a nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "star"),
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
        sheet.save(os.path.join(a.out, f"star-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
