#!/usr/bin/env python3
""""minibus" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the hull with its doorway) + wheel_1 (rear) / wheel_2 (front) on their axles + door
  (the passenger door, slides back along the side), the same in every style;
- ``PROPS``: proportions per style (length, height, windscreen, bonnet, tyres, axles, window band, door);
- ``draw_<style>(r, J, P)``: that style's own shapes (side view + the front view as swaps);
- ``build(style)``: skeleton + drawing + metadata + states closed / open (the door slid back) / on (head and tail
  lamps glow) + colour variants.

    python scripts/dev/assets/items/minibus.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/minibus.py --style simple --save

A one-box people carrier facing right: high white roof, short sloping bonnet, two rear side windows, a sliding
door in the middle, a cab window behind a raked windscreen.
Real size: 2.6 m tall, 5.9 m long, about 2.1 m wide (2.4 m over the mirrors).
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="minibus", name="minibus", emoji="1F690", group="travel_places", subgroup="transport-ground",
            tags=["minibus", "van", "people carrier", "shuttle", "camper", "vehicle", "transport", "road"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 260, "w": 590, "d": 240}, drawn="side",
            main="body", tier=2, aliases=["van", "shuttle bus", "passenger van", "minivan", "people carrier"])

SKELETON = {"body": (None, 0), "wheel_1": ("body", -1), "wheel_2": ("body", -1), "door": ("body", 1)}

# L length, H height, ws / hood_x windscreen top / foot x, hood its foot's height, nose the bonnet's front height,
# R tyre, xr / xf axles, wt / wb window band, roof the roof band's foot, d0 / d1 passenger door, W front width.
PROPS = {
    "rounded": {"L": 266, "H": 132, "ws": 66, "hood_x": 106, "hood": 72, "nose": 58, "R": 25, "xr": -78, "xf": 84,
                "sill": 17, "wt": 108, "wb": 72, "roof": 116, "d0": -28, "d1": 24, "W": 96, "rear": 2},
    "simple": {"L": 284, "H": 130, "ws": 74, "hood_x": 116, "hood": 70, "nose": 58, "R": 21, "xr": -98, "xf": 96,
               "sill": 15, "wt": 111, "wb": 73, "roof": 118, "d0": -26, "d1": 26, "W": 98, "rear": 2},
    "professional": {"L": 296, "H": 130, "ws": 74, "hood_x": 120, "hood": 70, "nose": 60, "R": 18, "xr": -94,
                     "xf": 102, "sill": 13, "wt": 113, "wb": 73, "roof": 119, "d0": -22, "d1": 30, "W": 104,
                     "rear": 2},
}


def joints(P):
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (P["xr"], -P["R"]), "wheel_2": (P["xf"], -P["R"]),
            "door": ((P["d0"] + P["d1"]) / 2, -(P["roof"] + P["sill"]) / 2)}


def part(r, J, pid, z=None):
    parent, z0 = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z0 if z is None else z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def inside(r, hull, window, fill, **kw):
    for pc in split_pieces(clip(hull, window) or []) if clip(hull, window) else []:
        r.poly(pc, fill, stroke="none", **kw)


def slope_x(P, y):
    """x of the windscreen line at height y."""
    return P["ws"] + (P["hood_x"] - P["ws"]) * (y + P["H"]) / (P["H"] - P["hood"])


def upper(P):
    """The hull from the rear foot round the roof, windscreen and bonnet to the front foot."""
    hx, H, sill = P["L"] / 2, P["H"], P["sill"]
    return [(-hx, -sill), (-hx + 3, -H), (P["ws"], -H), (P["hood_x"], -P["hood"]), (hx - 4, -P["nose"]),
            (hx, -sill)]


def arches(P, gap, step):
    """The hull's bottom line, front to rear, with both wheel arches cut in."""
    R, sill = P["R"], P["sill"]
    ar = R + gap
    out = []
    for ax in (P["xf"], P["xr"]):
        arc = [(ax + ar * math.cos(math.radians(t)), -R - ar * math.sin(math.radians(t)))
               for t in range(0, 181, step)]
        out += [(ax + ar, -sill)] + [p for p in arc if p[1] < -sill - 0.5] + [(ax - ar, -sill)]
    return out


def rear_panes(P, x0, gap):
    """The rear side windows between x0 and the door."""
    n, x1 = P["rear"], P["d0"] - gap
    w = (x1 - x0 - gap * (n - 1)) / n
    return [(x0 + i * (w + gap), w) for i in range(n)]


def cab_window(P, gap, pillar):
    """The cab side window: behind the raked windscreen pillar."""
    x0 = P["d1"] + gap
    return [(x0, -P["wt"]), (slope_x(P, -P["wt"]) - pillar, -P["wt"]), (slope_x(P, -P["wb"]) - pillar, -P["wb"]),
            (x0, -P["wb"])]


def seat(P):
    """A seat side-on inside the doorway: back, cushion and its box on the floor."""
    x, y = P["d0"] + 9, -P["sill"]
    return [(x, y - 62), (x + 10, y - 62), (x + 13, y - 32), (x + 33, y - 32), (x + 33, y - 20), (x + 28, y - 20), (x + 28, y - 4),
            (x + 12, y - 4), (x + 12, y - 20), (x + 4, y - 20)]


def lamp_side(P):
    return P["L"] / 2 - 9, -P["nose"] + 15


def lamp_front(P):
    return P["W"] / 2 - 16, -P["nose"] + 14


def draw_rounded(r, J, P):
    hx, H, R, sill = P["L"] / 2, P["H"], P["R"], P["sill"]
    part(r, J, "body")
    hull = even(fillet(upper(P), [14, 26, 24, 16, 18, 13], 6), 3)
    r.poly(hull, "$body", smooth=True)
    inside(r, hull, rect(-hx - 5, -H - 5, hx + 5, -P["roof"]), "$roof")
    r.rrect(-hx + 8, -sill - 11, P["L"] - 16, 10, 5, "$body.shade", stroke="none")
    for x, w in rear_panes(P, -hx + 15, 9):
        r.rrect(x, -P["wt"], w, P["wt"] - P["wb"], 9, "$window", stroke="none")
    r.poly(soft(cab_window(P, 9, 9), 9, count=30), "$window", stroke="none", smooth=True)
    r.rrect(P["d0"], -P["roof"] + 2, P["d1"] - P["d0"], P["roof"] - sill - 5, 9, "$inside", stroke="none")
    r.poly(soft(seat(P), [5, 5, 4, 5, 5, 2, 2, 2, 2, 4], count=48), "$seat", stroke="none", smooth=True)
    r.ellipse(slope_x(P, -P["wb"]) - 20, -P["wb"] - 4, 6, 10, "$tyre", stroke="none")
    lx, ly = lamp_side(P)
    r.ellipse(lx - 1, ly, 6, 8, "$lamp", stroke="none")
    r.ellipse(-hx + 9, -sill - 34, 4.5, 9, "$tail", stroke="none")
    r.rrect(hx - 28, -sill - 10, 23, 9, 4.5, "$metal", stroke="none")
    r.rrect(-hx + 5, -sill - 10, 21, 9, 4.5, "$metal", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    for s in (-1, 1):
        r.ellipse(s * (w2 + 3), -P["wb"] - 8, 8, 11, "$tyre")
    face = even(fillet([(-w2, -sill), (-w2 + 4, -H), (w2 - 4, -H), (w2, -sill)], [12, 26, 26, 12], 6), 3)
    r.poly(face, "$body", smooth=True)
    inside(r, face, rect(-w2 - 5, -H - 5, w2 + 5, -P["roof"]), "$roof")
    r.rrect(-w2 + 11, -P["wt"], P["W"] - 22, P["wt"] - P["hood"] + 2, 11, "$window", stroke="none")
    r.rrect(-w2 + 6, -sill - 11, P["W"] - 12, 10, 5, "$body.shade", stroke="none")
    fx, fy = lamp_front(P)
    r.rrect(-fx + 14, fy - 4, 2 * fx - 28, 8, 4, "$body.shade", stroke="none")
    for s in (-1, 1):
        r.circle(s * fx, fy, 8.5, "$lamp", stroke="none")
    r.rrect(-w2 + 3, -sill - 9, P["W"] - 6, 9, 4.5, "$metal", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}", z=2).circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$metal", stroke="none")
        r.capsule([wx - R * 0.3, wy], [wx + R * 0.3, wy], R * 0.19, R * 0.19, "$metal.shade", stroke="none")
        tx = (-1 if k == 1 else 1) * (w2 - 15)
        r.draw("front").rrect(tx - 9, -sill - 6, 18, sill + 6, 6, "$tyre").draw()
    part(r, J, "door")
    x0, x1, top, bot = P["d0"], P["d1"], -P["roof"] + 2, -sill - 3
    r.rrect(x0, top, x1 - x0, bot - top, 9, "$body.shade", stroke="none")
    r.rrect(x0 + 3, top + 3, x1 - x0 - 6, bot - top - 6, 7, "$body", stroke="none")
    r.rrect(x0 + 8, -P["wt"], x1 - x0 - 16, P["wt"] - P["wb"], 8, "$window", stroke="none")
    r.rrect(x1 - 21, -P["wb"] + 9, 15, 7.5, 3.5, "$inside", stroke="none")
    r.draw("front").draw()


def cut(r, pts, slot, slope=0.62):
    """Simple's straight-chord shade: the lower right corner of a face in the shade tone."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    a = (max(xs) + 1, min(ys) + (max(ys) - min(ys)) * (1 - slope))
    b = (max(xs) - (max(ys) - a[1]) * 0.85 - 1, max(ys) + 1)
    r.poly(pts, f"${slot}", stroke="none")
    dark = shade_split(pts, a, b, least=7)[1]
    if dark:
        r.poly(dark, f"${slot}.shade", stroke="none")


def draw_simple(r, J, P):
    hx, H, R, sill = P["L"] / 2, P["H"], P["R"], P["sill"]
    part(r, J, "body")
    base = upper(P)
    hull = fillet(base + arches(P, 3, 30), [3, 7, 5, 4, 5, 3] + [0] * 40, 3)
    r.poly(hull, "$body")
    inside(r, hull, rect(-hx - 5, -H - 5, hx + 5, -P["roof"]), "$roof")
    inside(r, hull, rect(-hx - 5, -sill - 11, hx + 5, -sill + 5), "$body.shade")
    for x, w in rear_panes(P, -hx + 13, 8):
        cut(r, rect(x, -P["wt"], x + w, -P["wb"]), "window")
    cut(r, cab_window(P, 8, 9), "window")
    r.rrect(P["d0"], -P["roof"], P["d1"] - P["d0"], P["roof"] - sill - 4, 2, "$inside", stroke="none")
    r.poly(seat(P), "$seat", stroke="none")
    mx = slope_x(P, -P["wb"]) - 22
    r.poly(rect(mx, -P["wb"] - 14, mx + 10, -P["wb"] + 5), "$tyre", stroke="none")
    lx, ly = lamp_side(P)
    r.poly([(lx - 6, ly - 7), (lx + 4, ly - 7), (lx + 5.5, ly + 7), (lx - 6, ly + 7)], "$lamp", stroke="none")
    r.poly(rect(-hx + 4, -sill - 45, -hx + 12, -sill - 26), "$tail", stroke="none")
    r.poly(rect(hx - 23, -sill - 9, hx - 1, -sill - 1), "$metal", stroke="none")
    r.poly(rect(-hx + 1, -sill - 9, -hx + 22, -sill - 1), "$metal", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    for s in (-1, 1):
        r.poly(rect(s * (w2 - 4), -P["wb"] - 20, s * (w2 + 10), -P["wb"] + 1), "$tyre")
    face = fillet([(-w2, -sill + 2), (-w2 + 5, -H), (w2 - 5, -H), (w2, -sill + 2)], [3, 7, 7, 3], 3)
    r.poly(face, "$body")
    inside(r, face, rect(-w2 - 5, -H - 5, w2 + 5, -P["roof"]), "$roof")
    inside(r, face, rect(-w2 - 5, -sill - 11, w2 + 5, -sill + 5), "$body.shade")
    cut(r, [(-w2 + 12, -P["wt"]), (w2 - 12, -P["wt"]), (w2 - 9, -P["hood"]), (-w2 + 9, -P["hood"])], "window")
    fx, fy = lamp_front(P)
    r.poly(rect(-fx + 13, fy - 4, fx - 13, fy + 4), "$body.shade", stroke="none")
    for s in (-1, 1):
        r.poly(rect(s * fx - 8, fy - 7, s * fx + 8, fy + 7), "$lamp", stroke="none")
    r.poly(rect(-w2 + 2, -sill - 9, w2 - 2, -sill - 1), "$metal", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.54, "$metal", stroke="none")
        for w, h in ((0.78, 0.35), (0.35, 0.78)):
            r.poly(rect(wx - R * w / 2, wy - R * h / 2, wx + R * w / 2, wy + R * h / 2), "$metal.shade",
                   stroke="none")
        tx = (-1 if k == 1 else 1) * (w2 - 14)
        r.draw("front").rrect(tx - 9, -sill - 4, 18, sill + 4, 2, "$tyre").draw()
    part(r, J, "door")
    x0, x1, top, bot = P["d0"], P["d1"], -P["roof"], -sill - 4
    r.rrect(x0, top, x1 - x0, bot - top, 2, "$body.shade", stroke="none")
    r.rrect(x0 + 2.5, top + 2.5, x1 - x0 - 5, bot - top - 10, 1.5, "$body", stroke="none")
    cut(r, rect(x0 + 8, -P["wt"], x1 - 8, -P["wb"]), "window")
    r.poly(rect(x1 - 22, -P["wb"] + 9, x1 - 8, -P["wb"] + 16.5), "$inside", stroke="none")
    r.draw("front").draw()


def gloss(r, x, top, bot, w=5, lean=10):
    r.poly([(x + lean, top), (x + lean + w, top), (x + w, bot), (x, bot)], "#ffffff", stroke="none", opacity=0.6)


def draw_professional(r, J, P):
    hx, H, R, sill = P["L"] / 2, P["H"], P["R"], P["sill"]
    part(r, J, "body")
    top = [(-hx + 1, -sill), (-hx, -P["wb"]), (-hx + 5, -H + 3), (-hx + 14, -H), (P["ws"] - 6, -H),
           (P["ws"] + 5, -H + 5), (P["hood_x"], -P["hood"]), (hx - 7, -P["nose"]), (hx - 1, -P["nose"] + 14),
           (hx, -sill)]
    hull = fillet(top + arches(P, 2.5, 15), [3, 12, 5, 6, 8, 6, 8, 8, 8, 3] + [0] * 60, 4)
    r.poly(hull, "$body")
    r.poly(clip(hull, rect(-hx - 5, -H - 5, hx + 5, -P["roof"])), "$roof", stroke="none")
    inside(r, hull, rect(-hx - 5, -sill - 11, hx + 5, -sill + 5), "$body.shade")
    r.rrect(-hx + 9, -P["wb"] + 6, P["L"] - 46, 4, 1.5, "$body.light", stroke="none")
    for x, w in rear_panes(P, -hx + 11, 6):
        r.rrect(x, -P["wt"], w, P["wt"] - P["wb"], 3, "$window")
        gloss(r, x + 5, -P["wt"] + 4, -P["wb"] - 4)
    cab = fillet(cab_window(P, 7, 8), 3)
    r.poly(cab, "$window")
    gloss(r, P["d1"] + 12, -P["wt"] + 4, -P["wb"] - 4)
    r.poly([(slope_x(P, -P["roof"]) + 0.5, -P["roof"] + 2), (slope_x(P, -P["wb"]) - 1.5, -P["wb"] - 2),
            (slope_x(P, -P["wb"]) - 6.5, -P["wb"] - 2), (slope_x(P, -P["roof"]) - 5, -P["roof"] + 2)], "$inside",
           stroke="none")
    r.rrect(P["d1"] + 9, -P["wb"] + 12, 13, 4.2, 1.5, "$inside", stroke="none")
    r.rrect(P["d0"], -P["roof"] + 1, P["d1"] - P["d0"], P["roof"] - sill - 3, 3, "$inside", stroke="none")
    r.poly(fillet(seat(P), [4, 4, 2, 3, 3, 1, 1, 1, 1, 3]), "$seat", stroke="none")
    mx = slope_x(P, -P["wb"]) - 18
    r.rrect(mx, -P["wb"] - 13, 9, 17, 3, "$tyre", stroke="none")
    lx, ly = lamp_side(P)
    r.poly(fillet([(lx - 9, ly - 7), (lx + 4, ly - 7), (lx + 7, ly + 6), (lx - 5, ly + 6)], 2), "$lamp")
    r.rrect(-hx + 2, -sill - 48, 6, 22, 2, "$tail")
    r.rrect(hx - 23, -sill - 9, 23, 8, 2.5, "$metal")
    r.rrect(-hx, -sill - 9, 23, 8, 2.5, "$metal")
    w2 = P["W"] / 2
    r.draw("front")
    for s in (-1, 1):
        r.poly(fillet(rect(s * (w2 - 5), -P["wb"] - 16, s * (w2 + 8), -P["wb"] + 3), 3), "$tyre")
    face = fillet([(-w2 + 1, -sill + 2), (-w2, -P["wb"]), (-w2 + 6, -H + 3), (-w2 + 16, -H), (w2 - 16, -H),
                   (w2 - 6, -H + 3), (w2, -P["wb"]), (w2 - 1, -sill + 2)], [3, 12, 5, 6, 6, 5, 12, 3], 4)
    r.poly(face, "$body")
    r.poly(clip(face, rect(-w2 - 5, -H - 5, w2 + 5, -P["roof"])), "$roof", stroke="none")
    inside(r, face, rect(-w2 - 5, -sill - 11, w2 + 5, -sill + 5), "$body.shade")
    r.poly(fillet([(-w2 + 12, -P["wt"]), (w2 - 12, -P["wt"]), (w2 - 7, -P["hood"]), (-w2 + 7, -P["hood"])], 4),
           "$window")
    gloss(r, -w2 + 16, -P["wt"] + 4, -P["hood"] - 5, w=8)
    fx, fy = lamp_front(P)
    r.rrect(-fx + 12, fy - 5, 2 * fx - 24, 10, 2, "$inside")
    for s in (-1, 1):
        r.poly(fillet([(s * (fx - 8), fy - 5), (s * (fx + 10), fy - 9), (s * (fx + 10), fy + 6),
                       (s * (fx - 8), fy + 6)], 2.5), "$lamp")
    r.rrect(-13, -sill - 18, 26, 6.5, 1.5, "$roof")
    r.rrect(-w2, -sill - 10, P["W"], 9, 3, "$metal")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.6, "$metal")
        for i in range(5):
            t = math.radians(90 + 72 * i)
            r.circle(wx + R * 0.36 * math.cos(t), wy - R * 0.36 * math.sin(t), R * 0.1, "$metal.shade",
                     stroke="none")
        r.circle(wx, wy, R * 0.15, "$metal.shade", stroke="none")
        tx = (-1 if k == 1 else 1) * (w2 - 14)
        r.draw("front").rrect(tx - 8, -sill - 3, 16, sill + 3, 2.5, "$tyre").draw()
    part(r, J, "door")
    x0, x1, dt, bot = P["d0"], P["d1"], -P["roof"] + 1, -sill - 2
    r.rrect(x0, dt, x1 - x0, bot - dt, 3, "$body.shade", stroke="none")
    r.rrect(x0 + 1.8, dt + 1.8, x1 - x0 - 3.6, bot - dt - 10.5, 2, "$body", stroke="none")
    r.rrect(x0 + 6, -P["wt"], x1 - x0 - 12, P["wt"] - P["wb"], 3, "$window")
    gloss(r, x0 + 10, -P["wt"] + 4, -P["wb"] - 4)
    r.rrect(x0 + 2, -P["wb"] + 6, x1 - x0 - 4, 4, 1, "$body.light", stroke="none")
    r.rrect(x1 - 18, -P["wb"] + 12, 13, 4.2, 1.5, "$inside", stroke="none")
    r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#3d8bff", "roof": "#fff3dc", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#d7dde4",
                "lamp": "#fff0b8", "tail": "#e8443a", "inside": "#3a4356", "seat": "#ff7a2e", "line": "#143468"},
    "simple": {"body": "#3d8bff", "roof": "#fff3dc", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#b8c4d2",
               "lamp": "#fff0b8", "tail": "#e8443a", "inside": "#3a4356", "seat": "#ff9a2e", "line": "#25549a"},
    "professional": {"body": "#3a7cc4", "roof": "#f8efdc", "window": "#b9d6ee", "tyre": "#555a63",
                     "metal": "#c4cad1", "lamp": "#f3dc92", "tail": "#c94a3f", "inside": "#555a63",
                     "seat": "#d9843a", "line": "#173250"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull with pillowy windows and chunky wheels set in front",
        "simple": "a cut-card hull with crisp windows, cut wheel arches and straight shade cuts",
        "professional": "a real-ratio passenger van with a mirror, panel lines, bolted hubs and glass gloss"}


def build(style: str) -> Rig:
    """One style of the minibus: the shared skeleton and metadata, that style's drawing, views, states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Minibus", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": -1}, "door": {"swap": "front"}})
    back = in_px(-(P["d1"] - P["d0"] - 5))
    for name, x in (("closed", 0), ("open", back), ("on", 0)):
        r.state(name, {"door": {"swap": "plain", "x": x}})
        r.state(f"{name}@front", {"door": {"swap": "front", "x": 0}})
    (lx, ly), (fx, fy) = lamp_side(P), lamp_front(P)
    r.glow((lx, ly), 11, GLOW[style], rays=0, parent="body", z=4)
    r.glow((-P["L"] / 2 + 6, -P["sill"] - 35), 8, COLOURS[style]["tail"], rays=0, parent="body", z=4, pid="glow_2")
    r.glow((-fx, fy), 11, GLOW[style], rays=0, view="front")
    r.glow((fx, fy), 11, GLOW[style], rays=0, view="front", pid="glow_2")
    for pid in ("glow", "glow_2"):
        r.data["views"]["front"][pid]["z"] = 4
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (
        f"{style.capitalize()} minibus (passenger van), side view facing right: {LOOK[style]}; blue body, cream "
        f"roof, colour variants {', '.join(VARIANTS)} (the body); front view with mirrors; drives with rolling "
        "wheels (wheel_1 rear, wheel_2 front). States closed (rest) / open (the passenger door, part door, slides "
        "back and shows the dark doorway with a seat) / on (head and tail lamps glow).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "minibus"),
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
        sheet.save(os.path.join(a.out, f"minibus-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
