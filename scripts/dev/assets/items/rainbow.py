#!/usr/bin/env python3
"""Rainbow in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0, the arch of bands) + cloud_l / cloud_r (a puff over each foot of the arch), the
  same in every style; one piece (sky props drift / float whole);
- ``PROPS``: proportions per style (arch radius, band count / thickness, facets, puff layout);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/rainbow.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/rainbow.py --style simple --save

Styles differ by shape language: rounded = five chunky toy-bright bands, big round puffs (overlapping circles on a
pill base), thick deep ink; simple = six bands cut as straight-sided segments, faceted puffs with a straight-chord
shade; professional = six slim restrained bands (the renderer edges each colour), cumulus puffs with a hard
underside shade and a light streak. The arch's first shape is its whole hull (outer band colour); the other bands
are stroke-none rings laid on it, so the outline runs once round the silhouette.

Rig coords: y down, the puffs' base on y 0, x 0 under the arch centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="rainbow", name="rainbow", emoji="1F308", group="travel_places", subgroup="sky & weather",
            tags=["rainbow", "sky", "weather", "colourful", "hope"], kind="prop", template="object_rigid",
            size_cm={"h": 250, "w": 500}, drawn="side", main="red", tier=1)

SKELETON = {"body": (None, 0), "cloud_l": ("body", 1), "cloud_r": ("body", 1)}

PROPS = {
    "rounded": {"R": 100, "T": 46, "cy": -16, "seg": 0, "puff": 76,
                "bands": ["red", "orange", "yellow", "green", "blue"]},
    "simple": {"R": 100, "T": 44, "cy": -16, "seg": 10, "puff": 76,
               "bands": ["red", "orange", "yellow", "green", "blue", "purple"]},
    "professional": {"R": 102, "T": 38, "cy": -18, "seg": 0, "puff": 80,
                     "bands": ["red", "orange", "yellow", "green", "blue", "purple"]},
}


def joints(P):
    return {"body": (0, 0), "cloud_l": (-P["puff"], 0), "cloud_r": (P["puff"], 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def ring(P, r_out, r_in, n=48):
    """Half annulus over the top from the left foot to the right foot (n steps; P["seg"] straight facets)."""
    steps = P["seg"] or n
    angs = [180 + 180 * i / steps for i in range(steps + 1)]
    out = [(r_out * math.cos(math.radians(a)), P["cy"] + r_out * math.sin(math.radians(a))) for a in angs]
    inn = [(r_in * math.cos(math.radians(a)), P["cy"] + r_in * math.sin(math.radians(a))) for a in angs[::-1]]
    return out + inn


def draw_arch(r, J, P):
    part(r, J, "body")
    k = len(P["bands"])
    w = P["T"] / k
    for i, slot in enumerate(P["bands"]):
        r_out = P["R"] - i * w
        r_in = P["R"] - P["T"] if i == 0 else P["R"] - (i + 1) * w
        smooth = not P["seg"]
        if i == 0:
            r.poly(ring(P, r_out, r_in), f"${slot}", smooth=smooth)
        else:
            r.poly(ring(P, r_out - 0.01, r_in), f"${slot}", smooth=smooth, stroke="none")


def arc(a, b, s, n):
    """n + 1 points from a to b on a circle arc bulging up (left of a -> b in y-down) by sagitta s."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    c = math.hypot(dx, dy)
    nx, ny = dy / c, -dx / c
    R = (c * c / 4 + s * s) / (2 * s)
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    cx, cy = mx - nx * (R - s), my - ny * (R - s)
    a0 = math.atan2(a[1] - cy, a[0] - cx)
    a1 = math.atan2(b[1] - cy, b[0] - cx)
    da = math.remainder(a1 - a0, math.tau)
    return [(cx + R * math.cos(a0 + da * i / n), cy + R * math.sin(a0 + da * i / n)) for i in range(n + 1)]


PUFF = {"valleys": [(-38, -6), (-30, -24), (-6, -40), (20, -32), (38, -8)], "bulge": [9, 13, 11, 9]}


def puff_contour(cx, facets=None, n=8, corner=7):
    v = [(cx + x, y) for x, y in PUFF["valleys"]]
    out = []
    for i in range(len(v) - 1):
        pts = arc(v[i], v[i + 1], PUFF["bulge"][i], facets[i] if facets else n)
        out += pts if i == 0 else pts[1:]
    (xr, yr), (xl, yl) = v[-1], v[0]
    if facets:
        return out + [(xr - corner * 0.5, 0), (xl + corner * 0.5, 0)]
    out += [(xr - 1, -2.5), (xr - corner, 0)]
    steps = 6
    out += [(xr - corner + (xl + corner - xr + corner) * i / steps, 0) for i in range(1, steps)]
    return out + [(xl + corner, 0), (xl + 1, -2.5)]


def draw_rounded(r, J, P):
    draw_arch(r, J, P)
    for pid, sx in (("cloud_l", -1), ("cloud_r", 1)):
        cx = sx * P["puff"]
        part(r, J, pid).capsule((cx - 26, -15), (cx + 26, -15), 15, fill="$cloud")
        for dx, dy, cr in ((-20, -26, 17), (4, -37, 21), (24, -24, 15)):
            r.circle(cx + dx, dy, cr, "$cloud")
        r.poly(crescent(cx + 2, -20, 33, 16, 5, 140, 10, 20), "$cloud.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    draw_arch(r, J, P)
    for pid, sx in (("cloud_l", -1), ("cloud_r", 1)):
        cx = sx * P["puff"]
        pts = puff_contour(cx, facets=[3, 4, 4, 3], corner=6)
        part(r, J, pid).poly(pts, "$cloud")
        _, dark = chord_split(pts, (cx - 24, 0.5), (cx + 40, -22))
        if dark:
            r.poly(dark, "$cloud.shade", stroke="none")


def draw_professional(r, J, P):
    draw_arch(r, J, P)
    for pid, sx in (("cloud_l", -1), ("cloud_r", 1)):
        cx = sx * P["puff"]
        part(r, J, pid).poly(puff_contour(cx, n=10), "$cloud")
        edge = []
        for i in range(25):
            t = i / 24
            x = cx - 30 + 62 * t
            edge.append((x, -9 * math.sin(math.pi * t) ** 0.3))
        r.poly([(cx + 32, 0), (cx - 30, 0)] + edge, "$cloud.shade", stroke="none")
        g = arc((cx - 26, -27), (cx - 4, -37), 6, 6)
        r.poly(g + [(x + 2, y + 5) for x, y in g[::-1][1:-1]], "$cloud.light", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"red": "#e8443a", "orange": "#ff7a2e", "yellow": "#ffd23f", "green": "#5cc46a", "blue": "#3d8bff",
                "cloud": "#ffffff", "line": "#5a1410"},
    "simple": {"red": "#e8443a", "orange": "#ff9a2e", "yellow": "#ffd23f", "green": "#5cc46a", "blue": "#3d8bff",
               "purple": "#9b6bff", "cloud": "#ffffff", "line": "#8c2a22"},
    "professional": {"red": "#c94a3f", "orange": "#d9843a", "yellow": "#e2b843", "green": "#4e9a58",
                     "blue": "#3a7cc4", "purple": "#7b5ea8", "cloud": "#eef2f7", "line": "#511e19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "five chunky toy-bright bands over big round puffs",
        "simple": "six bands cut as straight segments over faceted puffs",
        "professional": "six slim bands over cumulus puffs with a hard underside shade"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Rainbow", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} rainbow: {LOOK[style]}; one piece (drifts / floats whole). "
                             "Sky prop at a nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "rainbow"),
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
        sheet.save(os.path.join(a.out, f"rainbow-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
