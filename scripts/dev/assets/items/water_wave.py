#!/usr/bin/env python3
"""Water wave in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: the sea band the wave rises out of), piece_1 (a small swell behind, far side),
  piece_2 (the breaking wave: back slope, crest curling over to the right, a hollow barrel under the lip, a white
  foam cap on the crest), piece_3 (spray flying off the lip), piece_4 (a small swell in front of the trough); the
  same in every style. Default motion ripple (items row): the pieces lift one after another left -> right, so the
  water rolls through (back swell, the crest swells up and over, the spray flies, the front swell); drift moves it
  along. No ground shadow (sky & weather prop); the sea band is the ground strip;
- ``PROPS``: control points per style (the crest outline, swells, spray);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded: one soft chunky hull with a round lip end, round
  swell humps and spray balls, a scalloped foam cap; simple: a cut-card faceted wave, straight-chord shade, diamond
  spray; professional: a slimmer realistic curl with a deep barrel, a lighter face, hard underside shade, a light
  streak on the back slope, teardrop spray);
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/water_wave.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/water_wave.py --style simple --save

Rig coords: y down, ground at y 0 (the sea band's base), x 0 under the centre; the wave breaks to the right
(facing right); light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, spline  # noqa: E402

META = dict(id="water_wave", name="water wave", emoji="1F30A", group="travel_places", subgroup="sky & weather",
            tags=["water wave", "wave", "ocean", "sea", "surf", "breaker", "water", "weather"], kind="prop",
            template="object_rigid", drawn="side", main="water", tier=1,
            aliases=["ocean wave", "breaker", "surf", "sea wave", "tsunami"])
H_CM = 200

# part id: (parent, z, std) the swells and the crest rise from behind the sea band (its top line is the water
# surface in front: no seam at their roots, and a lifted piece never opens a gap); the spray flies in front
SKELETON = {"body": (None, 0, "body"), "piece_1": ("body", -3, None), "piece_2": ("body", -2, None),
            "piece_3": ("body", 3, None), "piece_4": ("body", -1, None)}

PROPS = {
    "rounded": {
        "wave": [(-70, -14), (64, -14), (66, -30), (52, -44), (40, -62), (34, -84), (38, -104), (50, -116),
                 (64, -116), (74, -106), (80, -94), (90, -100), (96, -118), (90, -142), (72, -160), (46, -172),
                 (16, -172), (-10, -160), (-32, -138), (-48, -108), (-60, -76), (-68, -44)],
        "foam": (10, 18), "roof": (5, 10), "face": (2, 6), "pivot": (0, -40),
        "swells": {"piece_1": (-82, -64, 34), "piece_4": (88, -54, 28)},
        "spray": [(116, -122, 9.5), (134, -150, 8.5), (106, -184, 8)], "sea": (-34, 3), "half_w": 116},
    "simple": {
        "wave": [(-68, -14), (64, -14), (64, -30), (50, -46), (38, -66), (34, -88), (40, -106), (54, -116),
                 (68, -112), (80, -94), (92, -104), (96, -126), (86, -150), (64, -166), (34, -174), (6, -168),
                 (-18, -152), (-38, -124), (-54, -88), (-66, -50)],
        "foam": (9, 16), "roof": (5, 9), "face": (2, 5), "pivot": (0, -40),
        "swells": {"piece_1": (-82, -62, 32), "piece_4": (88, -52, 27)},
        "spray": [(108, -138, 7), (114, -162, 6), (96, -172, 5.5)], "sea": (-34, 3), "half_w": 116},
    "professional": {
        "wave": [(-72, -14), (62, -14), (62, -28), (48, -40), (36, -58), (28, -80), (30, -102), (42, -118),
                 (58, -124), (72, -118), (82, -104), (86, -92), (92, -98), (98, -116), (94, -140), (78, -160),
                 (52, -174), (20, -176), (-8, -166), (-32, -144), (-50, -112), (-62, -78), (-70, -46)],
        "foam": (11, 19), "roof": (6, 11), "face": (2, 6), "pivot": (0, -40),
        "swells": {"piece_1": (-84, -58, 34), "piece_4": (88, -50, 28)},
        "spray": [(110, -132, 5), (118, -154, 4.5), (104, -170, 4)], "sea": (-32, 2.5), "half_w": 118},
}
PER = 6


def joints(P):
    sw = P["swells"]
    sx = sum(x for x, _y, _r in P["spray"]) / len(P["spray"])
    sy = sum(y for _x, y, _r in P["spray"]) / len(P["spray"])
    return {"body": (0, 0), "piece_1": (sw["piece_1"][0], -26), "piece_2": P["pivot"], "piece_3": (sx, sy),
            "piece_4": (sw["piece_4"][0], -26)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def inside(pt, poly):
    x, y = pt
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def band_in(hull, path, width, inset=0.0):
    """A band along an open run of the hull's edge (``path``), ``width(t)`` px deep into the hull (t 0..1 along
    the run), ``inset`` px off the edge: points for one stroke-none poly (foam cap, barrel shade, lit face)."""
    outer, inner = [], []
    n = len(path)
    for i, (x, y) in enumerate(path):
        a, b = path[max(i - 1, 0)], path[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L
        if not inside((x + nx * 3, y + ny * 3), hull):
            nx, ny = -nx, -ny
        t = i / max(1, n - 1)
        outer.append((round(x + nx * inset, 2), round(y + ny * inset, 2)))
        w = width(t)
        inner.append((round(x + nx * (inset + w), 2), round(y + ny * (inset + w), 2)))
    return outer + list(reversed(inner))


def run(dense, a, b):
    """The dense outline between control points a and b (spline: control k sits at k * PER)."""
    return dense[a * PER: b * PER + 1]


def sea_top(P, x0, x1, n=24):
    y0, amp = P["sea"]
    return [(x0 + (x1 - x0) * i / n, y0 + amp * math.sin(2.6 * math.pi * i / n + 0.5)) for i in range(n + 1)]


def hump(cx, top, hw, base=-18, n=16):
    """A swell hump: a rounded top from base y on both sides (a cosine bell)."""
    pts = [(cx + hw * (-1 + 2 * i / n), base + (top - base) * (0.5 + 0.5 * math.cos(math.pi * (-1 + 2 * i / n))))
           for i in range(n + 1)]
    return [(cx + hw, base + 6)] + list(reversed(pts)) + [(cx - hw, base + 6)]


def draw_rounded(r, J, P):
    hw = P["half_w"]
    part(r, J, "body")
    top = sea_top(P, hw - 4, -hw + 4)
    sea = [(-hw, -4), (hw, -4), (hw, P["sea"][0] + 6)] + top + [(-hw, P["sea"][0] + 6)]
    r.poly(even(fillet([(-hw, 0), (hw, 0)] + sea[2:], 8), 3), "$water", smooth=True)
    part(r, J, "piece_1")
    cx, ty, w = P["swells"]["piece_1"]
    r.poly(even(fillet(hump(cx, ty, w), 6), 3), "$water.shade", smooth=True)
    part(r, J, "piece_2")
    dense = spline(P["wave"], per=PER)
    hull = even(dense, 3)
    r.poly(hull, "$water", smooth=True)
    a, b = P["face"]
    r.poly(band_in(dense, run(dense, a, b), lambda t: 6 + 12 * math.sin(math.pi * t), 3), "$face", smooth=True,
           stroke="none")
    a, b = P["roof"]
    r.poly(band_in(dense, run(dense, a, b), lambda t: 3 + 7 * math.sin(math.pi * t), 3), "$water.shade",
           smooth=True, stroke="none")
    a, b = P["foam"]
    r.poly(band_in(dense, run(dense, a, b), lambda t: (5 + 10 * abs(math.sin(4.5 * math.pi * t))) *
                   min(1.0, 4 * t, 4 * (1 - t)) + 3, 2.5), "$foam", smooth=True, stroke="none")
    part(r, J, "piece_3")
    for x, y, rad in P["spray"]:
        r.circle(x, y, rad, "$foam")
    part(r, J, "piece_4")
    cx, ty, w = P["swells"]["piece_4"]
    r.poly(even(fillet(hump(cx, ty, w), 6), 3), "$water", smooth=True)


def facet_hump(cx, top, hw, base=-18):
    return [(cx + hw, base + 6), (cx + hw, base), (cx + hw * 0.55, top + (base - top) * 0.25),
            (cx + hw * 0.18, top), (cx - hw * 0.18, top), (cx - hw * 0.55, top + (base - top) * 0.25),
            (cx - hw, base), (cx - hw, base + 6)]


def draw_simple(r, J, P):
    hw = P["half_w"]
    part(r, J, "body")
    y0, amp = P["sea"]
    sea = [(-hw, 0), (hw, 0), (hw, y0 + 2), (hw * 0.5, y0 - amp), (0, y0 + amp), (-hw * 0.5, y0 - amp), (-hw, y0 + 2)]
    r.poly(fillet(sea, 3), "$water")
    _lit, dark = shade_split(sea, (hw + 10, -26), (hw * 0.2, 4), least=6)
    if dark:
        r.poly(dark, "$water.shade", stroke="none")
    part(r, J, "piece_1")
    cx, ty, w = P["swells"]["piece_1"]
    r.poly(fillet(facet_hump(cx, ty, w), 3), "$water.shade")
    part(r, J, "piece_2")
    hull = fillet(P["wave"], 3)
    r.poly(hull, "$water")
    W = P["wave"]
    a, b = P["face"]
    r.poly(band_in(W, W[a:b + 1], lambda t: 7 + 9 * math.sin(math.pi * t), 2), "$face", stroke="none")
    a, b = P["roof"]
    r.poly(band_in(W, W[a:b + 1], lambda t: 4 + 6 * math.sin(math.pi * t), 2), "$water.shade", stroke="none")
    a, b = P["foam"]
    edge = even(W[a:b + 1], 9, closed=False)
    r.poly(band_in(W, edge, lambda t: (5 + 8 * (round(t * (len(edge) - 1)) % 2)) * min(1.0, 3 * t + 0.3,
                                                                                         3 * (1 - t) + 0.3), 2),
           "$foam", stroke="none")
    part(r, J, "piece_3")
    for x, y, rad in P["spray"]:
        k = rad * 1.3
        r.poly([(x, y - k), (x + k * 0.75, y), (x, y + k), (x - k * 0.75, y)], "$foam")
    part(r, J, "piece_4")
    cx, ty, w = P["swells"]["piece_4"]
    pts = facet_hump(cx, ty, w)
    r.poly(fillet(pts, 3), "$water")
    _lit, dark = shade_split(pts, (cx + w + 6, ty + 6), (cx - w * 0.2, -8), least=6)
    if dark:
        r.poly(dark, "$water.shade", stroke="none")


def drop(x, y, rad, n=14):
    """A teardrop flying up and to the right (tail down-left)."""
    pts = [(x + rad * math.cos(2 * math.pi * i / n), y + rad * math.sin(2 * math.pi * i / n)) for i in range(n)
           if not 1.75 < 2 * math.pi * i / n < 2.95]
    tail = (x - rad * 1.35, y + rad * 1.35)
    k = min(range(len(pts)), key=lambda i: math.dist(pts[i], tail))
    return pts[:k] + [tail] + pts[k:]


def draw_professional(r, J, P):
    hw = P["half_w"]
    part(r, J, "body")
    top = sea_top(P, hw - 4, -hw + 4)
    sea = [(-hw, 0), (hw, 0), (hw, P["sea"][0] + 5)] + top + [(-hw, P["sea"][0] + 5)]
    r.poly(even(fillet(sea, 5), 3), "$water", smooth=True)
    r.poly([(-hw + 3, -2), (hw - 3, -2), (hw - 2, -9), (-hw + 2, -9)], "$water.shade", stroke="none")
    part(r, J, "piece_1")
    cx, ty, w = P["swells"]["piece_1"]
    r.poly(even(fillet(hump(cx, ty, w), 5), 3), "$water.shade", smooth=True)
    part(r, J, "piece_2")
    dense = spline(P["wave"], per=PER)
    r.poly(even(dense, 3), "$water", smooth=True)
    a, b = P["face"]
    r.poly(band_in(dense, run(dense, a, b), lambda t: 8 + 14 * math.sin(math.pi * t), 1.5), "$face", smooth=True)
    a, b = P["roof"]
    r.poly(band_in(dense, run(dense, a, b), lambda t: 2 + 7 * math.sin(math.pi * t), 1.5), "$water.shade",
           smooth=True, stroke="none")
    back = run(dense, P["foam"][1] + 1, P["foam"][1] + 3)
    r.poly(band_in(dense, back, lambda t: 3.5 * math.sin(math.pi * t), 12), "$water.light", smooth=True,
           stroke="none")
    a, b = P["foam"]
    r.poly(band_in(dense, run(dense, a, b), lambda t: (4 + 6 * abs(math.sin(5.5 * math.pi * t))) *
                   min(1.0, 4 * t, 4 * (1 - t)) + 2, 1.2), "$foam", smooth=True)
    part(r, J, "piece_3")
    for x, y, rad in P["spray"]:
        r.poly(drop(x, y, rad), "$foam", smooth=True)
    part(r, J, "piece_4")
    cx, ty, w = P["swells"]["piece_4"]
    r.poly(even(fillet(hump(cx, ty, w), 5), 3), "$water", smooth=True)


COLOURS = {
    "rounded": {"water": "#3d8bff", "face": "#8fd0ff", "foam": "#ffffff", "line": "#143468"},
    "simple": {"water": "#3d8bff", "face": "#8fd0ff", "foam": "#ffffff", "line": "#24539a"},
    "professional": {"water": "#3a7cc4", "face": "#7fb3e3", "foam": "#f7fbff", "line": "#1f4775"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Water wave", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, _y1 = bounds(r.shapes())
    meta = dict(META)
    meta["size_cm"] = {"h": H_CM, "w": round(H_CM * (x1 - x0) / -y0)}
    r.asset(style=style, **meta)
    r.view("side", {})
    look = {"rounded": "chunky soft", "simple": "cut-card faceted", "professional": "clean curling"}[style]
    r.data["description"] = (
        f"{style.capitalize()} water wave, side view: a {look} blue breaker rising out of a sea band and curling "
        "over to the right, white foam on the crest, a hollow under the lip, spray flying off it. Parts piece_1 "
        "(the swell behind), piece_2 (the breaking wave), piece_3 (spray), piece_4 (the swell in front): the "
        "default ripple motion lifts them one after another so the water rolls through; drift moves it along. "
        "The flat sea band works as a ground strip or a far-plane piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "water_wave"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"water_wave-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
