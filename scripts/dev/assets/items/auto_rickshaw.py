#!/usr/bin/env python3
""""auto rickshaw" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the tub, the hood and the two open doorways) + cabin (bench, driver's seat, handlebar, seen
  through the doorways) + wheel_1 (rear) / wheel_2 (front) on their axles + bench / saddle (drawing-less spots on the
  passenger bench and the driver's seat), the same in every style;
- ``PROPS``: proportions per style (length, height, tyres, axles, belt line, posts, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (side view + the front view as swaps);
- ``build(style)``: skeleton + drawing + metadata + states off / on (head and tail lamps) + colour variants.

    python scripts/dev/assets/items/auto_rickshaw.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/auto_rickshaw.py --style simple --save

A three-wheeled taxi facing right: a green tub with a yellow canvas hood, open sides, a raked windscreen over a
short nose, one wheel in front and two behind.
Real size: 1.7 m tall, 2.65 m long, 1.3 m wide.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, shade_split, split_pieces  # noqa: E402

META = dict(id="auto_rickshaw", name="auto rickshaw", emoji="1F6FA", group="travel_places",
            subgroup="transport-ground",
            tags=["auto rickshaw", "tuk tuk", "three-wheeler", "taxi", "vehicle", "transport", "road", "city"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 170, "w": 265, "d": 130}, drawn="side",
            main="body", tier=2, aliases=["tuk tuk", "tuk-tuk", "rickshaw", "autorickshaw", "three-wheeler",
                                          "motor rickshaw"])

SKELETON = {"cabin": ("body", -2, None), "body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"),
            "wheel_2": ("body", -1, "wheel_2"), "bench": ("body", 3, None), "saddle": ("body", 3, None),
            "bar": ("cabin", 3, None),
            "door": ("body", 0, None), "floor": ("body", 0, None)}

CM = 170 / 142  # cm per unit: a big head needs a higher hood to sit under
# L length, H height, R tyre, xr / xf axles, sill the tub's foot, floor, belt the hood's foot, roof the doorways' top,
# q the hood's rear quarter, p0 / p1 the middle post, bench / saddle seat tops, W front width.
PROPS = {
    "rounded": {"L": 206, "H": 168, "R": 23, "xr": -62, "xf": 72, "sill": 17, "floor": 34, "belt": 68, "roof": 144,
                "q": -66, "p0": -1, "p1": 13, "bench": 58, "saddle": 50, "W": 108},
    "simple": {"L": 216, "H": 156, "R": 20, "xr": -68, "xf": 77, "sill": 16, "floor": 30, "belt": 70, "roof": 134,
               "q": -70, "p0": 0, "p1": 11, "bench": 56, "saddle": 44, "W": 108},
    "professional": {"L": 222, "H": 142, "R": 17, "xr": -72, "xf": 82, "sill": 15, "floor": 26, "belt": 70,
                     "roof": 121, "q": -76, "p0": 0, "p1": 8, "bench": 58, "saddle": 43, "W": 108},
}


def joints(P):
    return {"body": (0, -P["H"] * 0.4), "cabin": (0, -P["floor"]), "wheel_1": (P["xr"], -P["R"]),
            "wheel_2": (P["xf"], -P["R"]), "bench": (P["q"] + 26, -P["bench"]),
            "saddle": (P["p1"] + 13, -P["saddle"]), "bar": (P["xf"] - 23, -P["belt"] - 14),
            "door": (0, -P["floor"]), "floor": (0, -P["floor"])}


def part(r, J, pid, z=None):
    parent, z0, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z0 if z is None else z)


def up(pts):
    """Points given as (x, height above the ground)."""
    return [(x, -h) for x, h in pts]


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def inside(r, hull, window, fill, **kw):
    kw.setdefault("stroke", "none")
    for pc in split_pieces(clip(hull, window) or []):
        r.poly(pc, fill, **kw)


def arch(P, ax, gap, step):
    """One wheel arch in the hull's foot, front to rear."""
    R, sill = P["R"], P["sill"]
    ar = R + gap
    arc = [(ax + ar * math.cos(math.radians(t)), -R - ar * math.sin(math.radians(t))) for t in range(0, 181, step)]
    return [p for p in arc if p[1] < -sill - 0.5]


def cut(r, pts, slot, slope=0.62):
    """Simple's straight-chord shade: the lower right corner of a face in the shade tone."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    a = (max(xs) + 1, min(ys) + (max(ys) - min(ys)) * (1 - slope))
    b = (max(xs) - (max(ys) - a[1]) * 0.85 - 1, max(ys) + 1)
    r.poly(pts, f"${slot}", stroke="none")
    dark = shade_split(pts, a, b, least=7)[1]
    if dark:
        r.poly(dark, f"${slot}.shade", stroke="none")


def gloss(r, x, top, bot, w=5, lean=10):
    r.poly([(x + lean, top), (x + lean + w, top), (x + w, bot), (x, bot)], "#ffffff", stroke="none", opacity=0.6)


def spots(r, J):
    part(r, J, "bench")
    part(r, J, "saddle")
    part(r, J, "bar")
    part(r, J, "floor")


def door_edge(r, J, P, hull, holes, shade=None):
    """The near side's lower edge round both doorways as a part of its own: it covers the legs of whoever sits inside."""
    top, x0, x1 = -P["belt"] + 14, P["q"] - 2, P["xf"] - 4
    runs = []
    for h in holes:  # the doorway's edge below the cut, rear to front
        h = clip(h, rect(x0 - 5, top, x1 + 5, 0))
        k = next(i for i in range(len(h)) if h[i - 1][1] <= top + 0.01 < h[i][1])
        run = h[k - 1:] + h[:k - 1]
        while run[-1][1] <= top + 0.01 and run[-2][1] <= top + 0.01:
            run.pop()
        runs.append(run if run[0][0] < run[-1][0] else run[::-1])
    runs.sort(key=lambda run: run[0][0])
    foot = clip(hull, rect(x0, top, x1, 0))
    k = next(i for i in range(len(foot)) if foot[i - 1][1] <= top + 0.01 and foot[i][1] <= top + 0.01)
    foot = foot[k:] + foot[:k]
    if foot[0][0] < foot[-1][0]:
        foot.reverse()
    part(r, J, "door")
    r.poly(foot + [q for run in runs for q in run], "$body", stroke="none")
    if shade:
        r.poly(shade, "$body.shade", stroke="none")
    for run in runs:
        r.line(run, "$line", LINE_W[r.data["asset"]["style"]], smooth=False)
    r.draw("front").draw()


def lamp_side(P):
    return P["L"] / 2 - 9, -P["belt"] + 12


def tail_side(P):
    return -P["L"] / 2 + 7, -P["sill"] - 30


def lamp_front(P):
    return 0, -P["belt"] + 17


def draw_rounded(r, J, P):
    hx, H, R, sill, fl, belt, top, q = (P[k] for k in ("L", "H", "R", "sill", "floor", "belt", "roof", "q"))
    hx /= 2
    part(r, J, "cabin")
    r.capsule([q + 6, -belt + 4], [q + 2, -belt - 24], 9, 9, "$seat")
    r.rrect(q - 4, -P["bench"], 40, 24, 9, "$seat")
    r.rrect(P["p1"] - 1, -P["saddle"], 31, 15, 7, "$seat")
    r.capsule([P["xf"] - 6, -belt + 2], [P["xf"] - 22, -belt - 13], 4.5, 4.5, "$tyre")
    part(r, J, "body")
    hull = even(fillet(up([(-hx, sill), (-hx + 2, H - 10), (-hx + 26, H), (52, H - 2), (hx - 24, belt + 6),
                           (hx, belt - 6), (hx, sill + 8), (P["xf"] - 24, sill)]), [16, 30, 40, 26, 18, 24, 18, 12], 6),
                3)
    rear = even(fillet(up([(q, belt - 20), (q, top), (P["p0"], top), (P["p0"], fl), (-23, fl), (-27, belt - 20)]),
                       [10, 16, 10, 9, 8, 9], 5), 3)
    front = even(fillet(up([(P["p1"], fl), (P["p1"], top), (45, top), (hx - 38, belt), (54, belt - 14), (48, fl)]),
                        [9, 10, 12, 10, 12, 9], 5), 3)
    r.poly(hull, "$body", holes=[rear, front])
    inside(r, hull, rect(-hx - 5, -H - 5, hx, -top), "$hood")
    inside(r, hull, rect(-hx - 5, -top - 1, q, -belt), "$hood")
    r.rrect(P["p0"] + 2, -fl - 14, P["p1"] - P["p0"] - 4, 28, 4, "$body", stroke="none")  # over the holes' seam
    r.rrect(-hx + 9, -belt + 7, 27, 8, 4, "$trim", stroke="none")
    lx, ly = lamp_side(P)
    r.ellipse(lx, ly, 6, 9, "$lamp", stroke="none")
    tx, ty = tail_side(P)
    r.ellipse(tx + 2, ty, 4.5, 8, "$tail", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    face = even(fillet(up([(-w2, sill), (-w2, belt), (-w2 + 8, H), (w2 - 8, H), (w2, belt), (w2, sill)]),
                       [18, 30, 34, 34, 30, 18], 6), 3)
    r.poly(face, "$body", smooth=True)
    inside(r, face, rect(-w2 - 5, -H - 5, w2 + 5, -top), "$hood")
    r.rrect(-w2 + 14, -top + 1, P["W"] - 28, top - belt - 4, 12, "$window", stroke="none")
    r.rrect(-15, -48, 30, 30, 13, "$body.shade", stroke="none")
    for s in (-1, 1):
        r.rrect(s * 30 - 10, -belt + 13, 20, 8, 4, "$trim", stroke="none")
    fx, fy = lamp_front(P)
    r.circle(fx, fy, 11, "$lamp", stroke="none")
    r.draw()
    door_edge(r, J, P, hull, [rear, front])
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}", z=2).circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$metal", stroke="none")
        r.capsule([wx - R * 0.3, wy], [wx + R * 0.3, wy], R * 0.19, R * 0.19, "$metal.shade", stroke="none")
        r.draw("front")
        for x in ((-w2 + 13, w2 - 13) if k == 1 else (0,)):
            r.rrect(x - 9, -30 if x else -38, 18, 30 if x else 38, 8, "$tyre")
        r.draw()
    spots(r, J)


def draw_simple(r, J, P):
    hx, H, R, sill, fl, belt, top, q = (P[k] for k in ("L", "H", "R", "sill", "floor", "belt", "roof", "q"))
    hx /= 2
    part(r, J, "cabin")
    r.poly(up([(q - 4, belt - 14), (q - 4, belt + 28), (q + 7, belt + 28), (q + 13, belt - 14)]), "$seat")
    r.poly(up([(q - 4, 43), (q - 4, P["bench"]), (q + 41, P["bench"]), (q + 37, 43)]), "$seat")
    r.poly(up([(P["p1"] - 4, P["saddle"] - 13), (P["p1"] - 4, P["saddle"]),
              (P["p1"] + 28, P["saddle"]), (P["p1"] + 25, P["saddle"] - 13)]),
           "$seat")
    x = P["xf"] - 6
    r.poly(up([(x, belt - 6), (x - 17, belt + 10), (x - 21, belt + 16), (x - 13, belt + 18), (x + 7, belt - 2)]),
           "$tyre")
    part(r, J, "body")
    base = up([(-hx, sill), (-hx, belt), (-hx + 7, H - 14), (-hx + 22, H), (54, H - 3), (62, H - 9),
               (hx - 24, belt + 6), (hx - 3, belt - 6), (hx, sill + 16)])
    hull = fillet(base + [(hx, -R - 8)] + arch(P, P["xf"], 4, 30) + [(P["xf"] - R - 4, -sill), (P["xr"] + R + 4, -sill)]
                  + arch(P, P["xr"], 4, 30) + [(P["xr"] - R - 4, -sill)],
                  [3, 3, 7, 8, 5, 4, 5, 6, 3] + [0] * 40, 3)
    rear = fillet(up([(q, belt - 23), (q + 4, top), (P["p0"], top), (P["p0"], fl), (-24, fl), (-29, belt - 23)]), 3)
    front = fillet(up([(P["p1"], fl), (P["p1"], top), (50, top), (hx - 38, belt), (57, belt - 12), (50, fl)]), 3)
    r.poly(hull, "$body", holes=[rear, front])
    inside(r, hull, rect(-hx - 5, -H - 5, hx, -top), "$hood")
    inside(r, hull, up([(-hx - 5, belt), (-hx - 5, top + 1), (q + 4, top + 1), (q, belt)]), "$hood")
    inside(r, hull, up([(q - 1, belt), (q + 4, top), (q - 9, top), (q - 20, belt)]), "$hood.shade")
    r.poly(rect(-24, -fl + 4, 52, -sill), "$body.shade", stroke="none")
    r.poly(rect(-hx + 4, -belt + 8, q - 3, -belt + 15), "$trim", stroke="none")
    lx, ly = lamp_side(P)
    r.poly([(lx - 7, ly - 6), (lx + 3, ly - 6), (lx + 5, ly + 8), (lx - 7, ly + 8)], "$lamp", stroke="none")
    tx, ty = tail_side(P)
    r.poly(rect(tx - 4, ty - 9, tx + 4, ty + 9), "$tail", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    face = fillet(up([(-w2 + 4, sill), (-w2, belt - 6), (-w2 + 6, H - 10), (-w2 + 18, H), (w2 - 18, H),
                      (w2 - 6, H - 10), (w2, belt - 6), (w2 - 4, sill)]), [3, 5, 6, 7, 7, 6, 5, 3], 3)
    r.poly(face, "$body")
    inside(r, face, rect(-w2 - 5, -H - 5, w2 + 5, -top), "$hood")
    cut(r, up([(-w2 + 14, top - 2), (w2 - 14, top - 2), (w2 - 10, belt + 5), (-w2 + 10, belt + 5)]), "window")
    corner = clip(face, up([(w2 + 2, belt - 16), (w2 + 2, 0), (20, 0), (20, sill + 6)]))
    if corner:
        r.poly(corner, "$body.shade", stroke="none")
    r.poly(up([(-15, sill), (-15, 42), (-10, 47), (10, 47), (15, 42), (15, sill)]), "$body.shade", stroke="none")
    r.poly(rect(-w2 + 9, -belt + 6, -22, -belt + 13), "$trim", stroke="none")
    r.poly(rect(22, -belt + 6, w2 - 9, -belt + 13), "$trim", stroke="none")
    fx, fy = lamp_front(P)
    r.poly([(fx + 11 * math.cos(math.radians(22.5 + 45 * i)), fy + 11 * math.sin(math.radians(22.5 + 45 * i)))
            for i in range(8)], "$lamp", stroke="none")
    r.draw()
    door_edge(r, J, P, hull, [rear, front], rect(-24, -fl + 4, 52, -sill))
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.54, "$metal", stroke="none")
        for w, h in ((0.78, 0.35), (0.35, 0.78)):
            r.poly(rect(wx - R * w / 2, wy - R * h / 2, wx + R * w / 2, wy + R * h / 2), "$metal.shade",
                   stroke="none")
        r.draw("front")
        for x in ((-w2 + 14, w2 - 14) if k == 1 else (0,)):
            r.rrect(x - 8, -28 if x else -37, 16, 28 if x else 37, 2, "$tyre")
        r.draw()
    spots(r, J)


def draw_professional(r, J, P):
    hx, H, R, sill, fl, belt, top, q = (P[k] for k in ("L", "H", "R", "sill", "floor", "belt", "roof", "q"))
    hx /= 2
    part(r, J, "cabin")
    r.poly(fillet(up([(q - 4, belt - 16), (q - 4, belt + 32), (q + 5, belt + 32), (q + 14, belt - 16)]), 3), "$seat")
    r.poly(fillet(up([(q - 4, 42), (q - 4, P["bench"]), (q + 45, P["bench"]), (q + 42, 42)]), 3), "$seat")
    r.poly(fillet(up([(P["p1"] - 4, P["saddle"] - 10), (P["p1"] - 4, P["saddle"]), (P["p1"] + 28, P["saddle"]),
                      (P["p1"] + 28, P["saddle"] - 10)]), 3), "$seat")
    r.poly(up([(P["p1"] + 8, fl - 4), (P["p1"] + 8, P["saddle"] - 10),
              (P["p1"] + 18, P["saddle"] - 10), (P["p1"] + 18, fl - 4)]), "$seat.shade")
    x = P["xf"] - 8
    r.capsule([x, -belt + 8], [x - 14, -belt - 13], 2.2, 2.2, "$metal")
    r.capsule([x - 10, -belt - 13], [x - 23, -belt - 16], 3, 3, "$tyre")
    part(r, J, "body")
    base = up([(-hx, sill + 3), (-hx, belt - 2), (-hx + 3, belt + 2), (-hx + 8, H - 18), (-hx + 26, H - 3), (-20, H),
               (52, H - 5), (62, H - 12), (hx - 26, belt + 8), (hx - 6, belt - 4), (hx, belt - 24), (hx, R + 12)])
    hull = fillet(base + arch(P, P["xf"], 3, 15) + [(P["xf"] - R - 3, -sill), (P["xr"] + R + 3, -sill)]
                  + arch(P, P["xr"], 3, 15) + [(P["xr"] - R - 3, -sill)],
                  [4, 3, 2, 14, 16, 30, 8, 5, 8, 9, 10, 3] + [0] * 60, 4)
    rear = fillet(up([(q, belt - 24), (q + 5, top), (P["p0"], top + 1), (P["p0"], fl), (-26, fl), (-31, belt - 24)]),
                  [3, 6, 3, 3, 5, 6], 4)
    front = fillet(up([(P["p1"], fl), (P["p1"], top + 1), (52, top - 1), (hx - 36, belt + 2), (60, belt - 14),
                       (54, fl)]), [3, 3, 4, 5, 8, 5], 4)
    r.poly(hull, "$body", holes=[rear, front])
    roof = clip(hull, rect(-hx - 5, -H - 5, hx, -top - 1))
    quarter = clip(hull, up([(-hx - 5, belt), (-hx - 5, top + 2), (q + 5, top + 2), (q, belt)]))
    r.poly(roof, "$hood", stroke="none")
    r.poly(quarter, "$hood", stroke="none")
    inside(r, hull, up([(q, belt), (q + 5, top + 1), (q - 4, top + 1), (q - 10, belt)]), "$hood.shade")
    r.poly(up([(-hx + 26, H - 7), (-hx + 34, H - 5), (6, H - 4), (6, H - 7.5)]), "$hood.light", stroke="none")
    r.poly(rect(-28, -fl + 3, 55, -sill), "$body.shade", stroke="none")
    r.rrect(-hx + 4, -belt + 9, q + hx - 8, 5, 1.5, "$trim", stroke="none")
    for i in range(3):
        r.rrect(-hx + 12, -belt + 21 + 6 * i, 14, 3, 1.2, "$body.shade", stroke="none")
    lx, ly = lamp_side(P)
    r.poly(fillet([(lx - 9, ly - 5), (lx, ly - 7), (lx + 5, ly + 7), (lx - 7, ly + 8)], 3), "$lamp")
    tx, ty = tail_side(P)
    r.rrect(tx - 5, ty - 8, 7, 16, 2, "$tail")
    w2 = P["W"] / 2
    r.draw("front")
    for s in (-1, 1):
        r.capsule([s * (w2 - 5), -belt - 14], [s * (w2 + 5), -belt - 18], 2, 2, "$tyre")
        r.rrect(min(s * (w2 + 2), s * (w2 + 10)), -belt - 31, 8, 15, 3, "$tyre")
    face = fillet(up([(-w2 + 4, sill + 2), (-w2, belt - 8), (-w2 + 3, belt + 4), (-w2 + 8, H - 14), (-w2 + 22, H),
                      (w2 - 22, H), (w2 - 8, H - 14), (w2 - 3, belt + 4), (w2, belt - 8), (w2 - 4, sill + 2)]),
                  [4, 8, 6, 10, 14, 14, 10, 6, 8, 4], 4)
    r.poly(face, "$body")
    r.poly(clip(face, rect(-w2 - 5, -H - 5, w2 + 5, -top)), "$hood", stroke="none")
    r.poly(up([(-w2 + 24, H - 4), (-w2 + 50, H - 4), (-w2 + 48, H - 8), (-w2 + 21, H - 8)]), "$hood.light",
           stroke="none")
    r.poly(fillet(up([(-w2 + 14, top - 2), (w2 - 14, top - 2), (w2 - 10, belt + 6), (-w2 + 10, belt + 6)]), 4),
           "$window")
    gloss(r, -w2 + 19, -top + 6, -belt - 10, w=8)
    r.capsule([4, -belt - 7], [26, -belt - 20], 1.4, 1.4, "$tyre", stroke="none")
    r.poly(up([(-w2 + 3, sill + 11), (w2 - 3, sill + 11), (w2 - 4, sill + 2), (-w2 + 4, sill + 2)]), "$body.shade",
           stroke="none")
    for s in (-1, 1):
        r.rrect(min(s * 20, s * (w2 - 8)), -belt + 9, w2 - 28, 5, 1.5, "$trim", stroke="none")
        r.rrect(s * (w2 - 14) - 5, -belt + 21, 10, 6, 2, "$hood")
    fx, fy = lamp_front(P)
    r.circle(fx, fy, 11, "$metal")
    r.circle(fx, fy, 8, "$lamp")
    r.poly(fillet(up([(-13, sill + 3), (-12, 45), (12, 45), (13, sill + 3)]), [2, 9, 9, 2], 4), "$body")
    r.draw()
    door_edge(r, J, P, hull, [rear, front], rect(-28, -fl + 3, 55, -sill))
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.58, "$metal")
        for i in range(4):
            t = math.radians(45 + 90 * i)
            r.circle(wx + R * 0.35 * math.cos(t), wy - R * 0.35 * math.sin(t), R * 0.1, "$metal.shade", stroke="none")
        r.circle(wx, wy, R * 0.15, "$metal.shade", stroke="none")
        r.draw("front")
        for x in ((-w2 + 13, w2 - 13) if k == 1 else (0,)):
            r.rrect(x - 6, -26 if x else -34, 12, 26 if x else 34, 2.5, "$tyre")
        r.draw()
    spots(r, J)


COLOURS = {
    "rounded": {"body": "#5cc46a", "hood": "#ffd23f", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#d7dde4",
                "lamp": "#fff0b8", "tail": "#e8443a", "seat": "#a8653a", "trim": "#fff3dc", "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "hood": "#ffd23f", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#b8c4d2",
               "lamp": "#fff0b8", "tail": "#e8443a", "seat": "#a8653a", "trim": "#fff3dc", "line": "#2e7a38"},
    "professional": {"body": "#4e9a58", "hood": "#e2b843", "window": "#b9d6ee", "tyre": "#555a63",
                     "metal": "#c4cad1", "lamp": "#f3dc92", "tail": "#c94a3f", "seat": "#975f3c", "trim": "#f8efdc",
                     "line": "#1f3e23"},
}
# Variant: (body, hood, ink) per style.
VARIANTS = {
    "yellow": {"rounded": ("#ffd23f", "#6b7380", "#5a4510"), "simple": ("#ffd23f", "#6b7380", "#8c6512"),
               "professional": ("#e2b843", "#626872", "#5a4518")},
    "blue": {"rounded": ("#3d8bff", "#fff3dc", "#143468"), "simple": ("#3d8bff", "#fff3dc", "#25549a"),
             "professional": ("#3a7cc4", "#f8efdc", "#173250")},
    "red": {"rounded": ("#e8443a", "#ffd23f", "#5a1410"), "simple": ("#e8443a", "#ffd23f", "#891710"),
            "professional": ("#c94a3f", "#e2b843", "#501d19")},
}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull with a pillowy hood and chunky wheels set in front",
        "simple": "a cut-card hull with crisp doorways, cut wheel arches and straight shade cuts",
        "professional": "a real-ratio three-wheeler with a canvas hood, engine louvres, bolted hubs and thin colour "
                        "edges"}


def build(style: str) -> Rig:
    """One style of the auto rickshaw: the shared skeleton and metadata, that style's drawing, views, states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Auto rickshaw", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **{**META, "size_cm": {**META["size_cm"], "h": round(CM * P["H"])}})
    DRAW[style](r, J, P)
    r.mark("saddle", use="astride", faces="front").mark("bench", use="sit", faces="front").mark("bar", use="hold")
    r.mark("floor", use="feet")
    for pid in ("door", "wheel_1", "wheel_2"):  # the near side, before whoever sits inside
        r.mark(pid, use="over")
    r.data["parts"].sort(key=lambda p: p["id"] != "body")  # the root first
    r.on("cabin", "front").draw()
    r.view("front", {"body": {"swap": "front"}, "cabin": {"swap": "front"}, "door": {"swap": "front"},
                     "wheel_1": {"swap": "front", "z": -1}, "wheel_2": {"swap": "front", "z": 1}})
    r.state("off", {})
    r.state("on", {})
    r.glow(lamp_side(P), 11, GLOW[style], rays=0, parent="body", z=4)
    r.glow(tail_side(P), 8, COLOURS[style]["tail"], rays=0, parent="body", z=4, pid="glow_2")
    r.glow(lamp_front(P), 13, GLOW[style], rays=0, view="front")
    r.data["views"]["front"]["glow"]["z"] = 4
    for name, per in VARIANTS.items():
        fill, hood, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "hood": hood, "line": ink})
    r.data["description"] = (
        f"{style.capitalize()} auto rickshaw (tuk-tuk, three-wheeled taxi), side view facing right: {LOOK[style]}; "
        "green body, yellow canvas hood, open doorways with a passenger bench, driver's seat and handlebar; colour "
        "variants yellow (grey hood), blue (cream hood), red (yellow hood); front view with one wheel in front and two "
        "behind; drives with rolling wheels (wheel_1 rear, wheel_2 front). States off (rest) / on (head and tail lamps "
        "glow). Drawing-less parts bench (passenger) and saddle (driver) on the seat tops: the verb ride "
        "with to {id, part: saddle} seats a driver there, hands on the handlebar (part bar), part bench a passenger; "
        "both sit inside, legs behind the door edge (part door).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "auto_rickshaw"),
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
        sheet.save(os.path.join(a.out, f"auto_rickshaw-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
