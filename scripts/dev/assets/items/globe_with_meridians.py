#!/usr/bin/env python3
"""Globe with meridians in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, pivot at the sphere's centre, resting on y 0), the same in every style;
- ``PROPS``: proportions per style (radius, tilt of the parallels, grid line width, facets);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the green colour variant.

    python scripts/dev/assets/items/globe_with_meridians.py                  # every style: check sheets (no save)
    python scripts/dev/assets/items/globe_with_meridians.py --style simple --save

The grid: a centre meridian, one meridian ellipse each side (bands that taper to nothing at the poles), the
equator and two parallels as front-half ellipse arcs (the globe seen a little from above), all clipped inside
the sphere as stroke-none markings.

Styles differ by shape language: rounded = one soft ball with thick light bands and a soft lower-right shade
crescent, no gloss; simple = a 14-facet ball with faceted grid bands and one straight-chord shade; professional =
a true sphere with thin grid lines, a hard shade crescent and a white gloss streak top left.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, crescent, ellipse_points, thick  # noqa: E402

META = dict(id="globe_with_meridians", name="globe with meridians", emoji="1F310", group="travel_places",
            subgroup="place-map", tags=["globe", "world", "internet", "web", "meridians", "earth", "network"],
            kind="object", template="object_rigid", drawn="side", main="globe", tier=1,
            aliases=["globe", "internet", "world wide web"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"R": 66, "tilt": 16, "w": 7.0, "mer": 0.5, "lat": 42, "size": {"h": 30, "w": 30}},
    "simple": {"R": 66, "tilt": 16, "w": 5.5, "mer": 0.52, "lat": 42, "n": 14, "size": {"h": 30, "w": 30}},
    "professional": {"R": 68, "tilt": 16, "w": 2.6, "mer": 0.55, "lat": 40, "size": {"h": 30, "w": 30}},
}


def joints(P):
    return {"body": (0, -P["R"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def arc(cx, cy, rx, ry, a0, a1, n=24):
    """Points along an ellipse from angle a0 to a1 (degrees, 0 = right, 90 = down)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def grid(P, cy, n=48, mitre=False, R=None):
    """The grid's band polygons (unclipped): meridian rings as (outer, hole) pairs, the centre meridian and the
    parallels as thick polylines. n = points per ring (simple: its facet count, faceted bands)."""
    R = R or P["R"]
    w, t = P["w"], math.radians(P["tilt"])
    join = "mitre" if mitre else "round"
    rings = []
    rx = R * P["mer"]
    rings.append((ellipse_points(0, cy, rx + w / 2, R - 0.5, n, 0), ellipse_points(0, cy, rx - w / 2, R - 0.5, n, 0)))
    lines = [thick([(0, cy - R + 1), (0, cy + R - 1)], w, cap="butt")]
    k = max(6, n // 2)
    for lat in (0, P["lat"], -P["lat"]):
        phi = math.radians(lat)
        c = cy - R * math.sin(phi) * math.cos(t)
        lines.append(thick(arc(0, c, R * math.cos(phi), R * math.cos(phi) * math.sin(t), 0, 180, k), w,
                           join=join, cap="butt"))
    return rings, lines


def clipped(shapes, window):
    return [s for s in (clip(p, window) for p in shapes) if s]


def draw_rounded(r, J, P):
    R = P["R"]
    cy = -R
    part(r, J, "body")
    r.ellipse(0, cy, R, R, "$globe")
    r.poly(crescent(0, cy, R - 3, R - 3, -20, 110, 17), "$globe.shade", smooth=True, stroke="none")
    win = ellipse_points(0, cy, R - 2.5, R - 2.5, 48)
    rings, lines = grid(P, cy)
    for outer, hole in rings:
        r.poly(outer, "$grid", holes=[hole], smooth=True, stroke="none")
    for p in clipped(lines, win):
        r.poly(p, "$grid", stroke="none")


def draw_simple(r, J, P):
    R, n = P["R"], P["n"]
    Rf = R * math.cos(math.pi / n)
    cy = -Rf
    least = 3.6
    part(r, J, "body")
    face = ellipse_points(0, cy, R, R, n, 90 + 180 / n)
    a, b = (-R * 0.7, cy + R), (R, cy - R * 0.4)
    lit, dark = chord_split(face, a, b, least=6)
    r.poly(face, "$globe")
    r.poly(dark, "$globe.shade", stroke="none")
    win = ellipse_points(0, cy, R - 3, R - 3, n, 90 + 180 / n)
    R = Rf - 2.5
    rings, lines = grid(P, cy, n=n, mitre=True, R=R)
    for outer, hole in rings:
        for sgn in (1, -1):
            o = [p for p in outer if p[0] * sgn > 0.5] + [(0, cy - R + 0.5), (0, cy + R - 0.5)]
            h = [p for p in hole if p[0] * sgn > 0.5]
            o.sort(key=lambda p: p[1])
            h.sort(key=lambda p: -p[1])
            band = o + h
            for piece, fill in zip(chord_split(band, a, b, least=least), ("$grid", "$grid.shade")):
                if piece:
                    r.poly(piece, fill, stroke="none")
    for p in clipped(lines, win):
        for piece, fill in zip(chord_split(p, a, b, least=least), ("$grid", "$grid.shade")):
            if piece:
                r.poly(piece, fill, stroke="none")


def draw_professional(r, J, P):
    R = P["R"]
    cy = -R
    part(r, J, "body")
    r.ellipse(0, cy, R, R, "$globe")
    r.poly(crescent(0, cy, R - 1, R - 1, -35, 125, 15), "$globe.shade", smooth=True, stroke="none")
    win = ellipse_points(0, cy, R - 1.2, R - 1.2, 64)
    rings, lines = grid(P, cy, n=64)
    for outer, hole in rings:
        r.poly(outer, "$grid", holes=[hole], smooth=True, stroke="none")
    for p in clipped(lines, win):
        r.poly(p, "$grid", stroke="none")
    r.ellipse(-R * 0.76, cy - R * 0.2, 3.6, 11, "#ffffff", rotate=22, stroke="none")


COLOURS = {
    "rounded": {"globe": "#3d8bff", "grid": "#bfe3ff", "line": "#143468"},
    "simple": {"globe": "#3d8bff", "grid": "#bfe3ff", "line": "#1f4f99"},
    "professional": {"globe": "#3a7cc4", "grid": "#b4d6f2", "line": "#183454"},
}
GREEN = {
    "rounded": {"globe": "#5cc46a", "grid": "#dcf5d0", "line": "#1f4a24"},
    "simple": {"globe": "#5cc46a", "grid": "#dcf5d0", "line": "#2f6e38"},
    "professional": {"globe": "#4e9a58", "grid": "#cde8c6", "line": "#1f3e23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft ball with thick light grid bands", "simple": "a 14-facet ball with faceted grid bands "
        "and a straight-chord shade", "professional": "a sphere with thin grid lines, a hard shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Globe with meridians", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "green", colours=GREEN[style])
    r.data["description"] = (f"{style.capitalize()} globe with meridians (the internet / world globe): {LOOK[style]}; "
                             f"meridians meet at the poles, the equator and two parallels bow down; colour "
                             f"variant green.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "globe_with_meridians"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"globe_with_meridians-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
