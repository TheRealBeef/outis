#!/usr/bin/env python3
""""articulated lorry" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the tractor unit, cab + chassis + coupling plate) + trailer (its own part, pivot on the
  coupling) + legs (the trailer's landing legs) + wheel_1 / wheel_2 (trailer axles) + wheel_3 (drive axle) + wheel_4
  (steering axle) + door (cab door, front hinge) + text (drawing-less writing area on the trailer side);
- ``PROPS``: proportions per style (lengths, cab height, floor, wheel size, axles, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (side view + the front view as swaps);
- ``build(style)``: skeleton + drawing + metadata + states off / on (headlamps glow) / open (cab door swung out) /
  uncoupled (the tractor pulls clear, the trailer stands on its legs) + colour variants red / blue.

    python scripts/dev/assets/items/articulated_lorry.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/articulated_lorry.py --style simple --save

The look in every style: a long cream trailer box on two rear axles, a dark coupling gap, and a tall flat-fronted
green cab with a roof deflector sweeping up to the trailer. Styles differ by shape language: rounded = short and
chunky, pillowy box and bubble cab, big wheels; simple = straight blocks with small corners and one straight-chord
shade; professional = real-ratio lorry with side guard, tank, mirror, sleeper window, colour edges and gloss.

Rig coords: facing right, y down, ground at y 0, x 0 under the middle; light from the top left.
Real size about 4 m tall, 12.5 m long, 2.55 m wide.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, fillet, in_px, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="articulated_lorry", name="articulated lorry", emoji="1F69B", group="travel_places",
            subgroup="transport-ground", kind="vehicle", template="vehicle_wheeled", drawn="side", main="body", tier=2,
            size_cm={"h": 400, "w": 1250, "d": 255},
            tags=["articulated lorry", "lorry", "truck", "semi", "trailer", "freight", "haulage", "vehicle",
                  "transport", "road"],
            aliases=["semi truck", "semi-trailer truck", "tractor trailer", "big rig", "artic", "HGV"])

SKELETON = {"body": (None, 0, "body"), "trailer": ("body", 1, None), "legs": ("trailer", -2, None),
            "wheel_1": ("trailer", 2, "wheel_1"), "wheel_2": ("trailer", 2, "wheel_2"),
            "wheel_3": ("body", 2, "wheel_3"), "wheel_4": ("body", 2, "wheel_4"),
            "door": ("body", 1, "door"), "text": ("trailer", 3, None)}

# hx half length, H trailer height, F trailer floor, tf trailer front, c0 cab rear, cab roof height, belt window foot,
# sill cab foot, R wheel radius, axles, leg x, rail rear end of the tractor chassis, W cab / Wb box front width,
# d0 / d1 door, leg0 the stowed leg's length
PROPS = {
    "rounded": {"hx": 172, "H": 136, "F": -50, "tf": 82, "c0": 94, "cab": 112, "belt": -66, "sill": 16, "R": 21,
                "x1": -126, "x2": -78, "x3": 50, "x4": 136, "leg": -20, "rail": 22, "W": 90, "Wb": 96,
                "d0": 104, "d1": 157, "leg0": 24},
    "simple": {"hx": 190, "H": 130, "F": -44, "tf": 100, "c0": 114, "cab": 106, "belt": -62, "sill": 13, "R": 18,
               "x1": -148, "x2": -106, "x3": 72, "x4": 154, "leg": 0, "rail": 46, "W": 84, "Wb": 89,
               "d0": 124, "d1": 177, "leg0": 20},
    "professional": {"hx": 206, "H": 124, "F": -39, "tf": 116, "c0": 132, "cab": 104, "belt": -60, "sill": 11,
                     "R": 15.5, "x1": -160, "x2": -124, "x3": 90, "x4": 175, "leg": 22, "rail": 62, "W": 79,
                     "Wb": 82, "d0": 153, "d1": 197, "leg0": 17},
}


def joints(P):
    R = P["R"]
    return {"body": (P["c0"], P["F"]), "trailer": (P["x3"], P["F"]), "legs": (P["leg"], P["F"] + 2),
            "wheel_1": (P["x1"], -R), "wheel_2": (P["x2"], -R), "wheel_3": (P["x3"], -R), "wheel_4": (P["x4"], -R),
            "door": (P["d1"], (P["belt"] - P["cab"]) / 2), "text": ((P["tf"] - P["hx"]) / 2, text_y(P))}


def text_y(P):
    return (-P["H"] + P["F"] - 16) / 2


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def inside(r, hull, window, fill, **kw):
    """The piece of a hull inside a convex window, as a marking."""
    for pc in split_pieces(clip(hull, window) or []):
        r.poly(pc, fill, stroke="none", **kw)


def cab_corners(P):
    """Cab side: foot, back wall, deflector top, roof, raked screen, flat nose, foot."""
    hx, c0, cab = P["hx"], P["c0"], P["cab"]
    return [(c0, -P["sill"]), (c0, -P["H"] + 3), (c0 + 12, -P["H"] + 3), (hx - 22, -cab), (hx - 11, -cab),
            (hx - 1, P["belt"] + 2), (hx, -P["sill"])]


def disc(cx, cy, R, n=24):
    return [(cx + R * math.cos(2 * math.pi * i / n), cy + R * math.sin(2 * math.pi * i / n)) for i in range(n)]


def door_poly(P, inset=0):
    """The door over the front wheel; ``inset`` > 0 gives its window (belt line up)."""
    top, foot = -P["cab"] + 9, -2 * P["R"] - 7
    if inset:
        top, foot = top + inset, P["belt"]
    k = (top + P["cab"]) / (P["belt"] + P["cab"])
    lean = 9 * (1 - k)
    return [(P["d0"] + inset, foot), (P["d0"] + inset, top), (P["d1"] - inset - lean, top),
            (P["d1"] - inset, P["belt"]), (P["d1"] - inset, foot)][: 4 if inset else 5]


def doorway(P, by=1.6):
    """The dark doorway, a little inside the door so no hairline of it shows round the closed door."""
    pts = door_poly(P)
    cx, cy = (P["d0"] + P["d1"]) / 2, (pts[0][1] + pts[1][1]) / 2
    return [(x - math.copysign(by, x - cx), y - math.copysign(by, y - cy)) for x, y in pts]


def lamp_side(P):
    return (P["hx"] - 6, -P["sill"] - 17), 5.5


def lamp_front(P):
    w = P["W"] / 2
    return [(-w + 13, -P["sill"] - 17), (w - 13, -P["sill"] - 17)], 6.0


def tractor_frame(P):
    """Chassis rail behind the cab + coupling plate; the trailer rests on it."""
    F = P["F"]
    return [(P["rail"], F + 13), (P["rail"], F + 5), (P["x3"] - 17, F + 5), (P["x3"] - 12, F - 1),
            (P["x3"] + 15, F - 1), (P["x3"] + 20, F + 5), (P["c0"] + 10, F + 5), (P["c0"] + 10, F + 13)]


def draw_rounded(r, J, P):
    hx, H, F, tf, c0, sill, R = (P[k] for k in ("hx", "H", "F", "tf", "c0", "sill", "R"))
    part(r, J, "body")
    r.poly(soft(tractor_frame(P), 3, count=60), "$frame", smooth=True)
    r.poly(soft(rect(tf - 6, -H + 18, c0 + 12, F + 12), 4, count=48), "$frame", smooth=True)
    cab = soft(cab_corners(P), [9, 9, 9, 14, 12, 14, 10], count=72)
    r.poly(cab, "$body", smooth=True)
    inside(r, cab, rect(c0 - 5, -sill - 11, hx + 5, 0), "$body.shade")
    inside(r, cab, disc(P["x4"], -R, R + 5), "$frame")
    r.poly(soft(doorway(P), 6, count=36), "$interior", stroke="none", smooth=True)
    (lx, ly), lr = lamp_side(P)
    r.ellipse(lx - 1, ly, lr * 0.85, lr * 1.2, "$lamp", stroke="none")
    w, b = P["W"] / 2, P["Wb"] / 2
    r.draw("front")
    fcab = soft([(-w + 2, -sill), (-w, -P["cab"]), (w, -P["cab"]), (w - 2, -sill)], [10, 18, 18, 10], count=60)
    r.poly(fcab, "$body", smooth=True)
    inside(r, fcab, rect(-w - 5, -sill - 9, w + 5, 0), "$body.shade")
    r.poly(soft(rect(-w + 10, -P["cab"] + 13, w - 10, P["belt"] + 2), 9, count=36), "$window", stroke="none",
           smooth=True)
    pts, lr = lamp_front(P)
    for x, y in pts:
        r.ellipse(x, y, lr, lr, "$lamp", stroke="none")
    r.poly(soft(rect(-18, pts[0][1] - 9, 18, pts[0][1] + 6), 5, count=28), "$frame", stroke="none", smooth=True)
    r.draw()

    part(r, J, "trailer")
    r.poly(soft(rect(-hx + 14, F - 6, P["leg"] + 12, F + 12), 5, count=48), "$frame", smooth=True)
    box = soft(rect(-hx, -H, tf, F), [14, 14, 10, 10], count=200)
    r.poly(box, "$cargo", smooth=True)
    inside(r, box, rect(-hx - 5, F - 17, tf + 5, F + 5), "$body")
    r.ellipse(-hx + 9, F - 27, 4.6, 6.5, "$tail", stroke="none")
    r.draw("front")
    r.poly(soft(rect(-b, -H, b, F), [14, 14, 8, 8], count=56), "$cargo", smooth=True)
    r.draw()

    part(r, J, "legs")
    r.rrect(P["leg"] - 5, F, 10, P["leg0"], 3, "$metal").draw("front").draw()
    for k in (1, 2, 3, 4):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(x, y, R, "$tyre").circle(x, y, R * 0.55, "$metal", stroke="none")
        r.capsule([x - 3.5, y], [x + 3.5, y], 4.5, 4.5, "$metal.shade", stroke="none")
        front_wheel(r, P, k, 17, 6)
    part(r, J, "door")
    d = door_poly(P)
    r.poly(soft(d, 6, count=36), "$body", stroke="none", smooth=True)
    r.poly(soft(door_poly(P, 6), 6, count=28), "$window", stroke="none", smooth=True)
    r.poly(soft(rect(P["d0"] + 6, P["belt"] + 5, P["d0"] + 20, P["belt"] + 14), 4, count=16), "$body.shade",
           stroke="none", smooth=True)
    r.draw("front").draw()


def front_wheel(r, P, k, wide, rad):
    """Front view: the steering pair, one tyre on each of the tractor's wheel parts."""
    r.draw("front")
    if k > 2:
        x = (-1 if k == 4 else 1) * (P["W"] / 2 - wide / 2 - 4)
        r.rrect(x - wide / 2, -P["sill"] - 5, wide, P["sill"] + 5, rad, "$tyre")
    r.draw()


def shaded(r, pts, slot, a, b, **kw):
    """A face cut by simple's one straight chord: lit base + shade piece."""
    r.poly(pts, f"${slot}", **kw)
    _, dark = shade_split(pts, a, b, least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, f"${slot}.shade", stroke="none")


def draw_simple(r, J, P):
    hx, H, F, tf, c0, sill, R = (P[k] for k in ("hx", "H", "F", "tf", "c0", "sill", "R"))
    a, b = (hx - 42, 0), (hx + 8, P["belt"])  # clear of the door, so the cut stays one line
    part(r, J, "body")
    r.poly(tractor_frame(P), "$frame")
    r.poly(rect(tf - 6, -H + 20, c0 + 6, F + 12), "$frame")
    cab = fillet(cab_corners(P), [3, 3, 3, 5, 4, 4, 3])
    shaded(r, cab, "body", a, b)
    inside(r, cab, disc(P["x4"], -R, R + 4, 12), "$frame")
    r.poly(doorway(P), "$interior", stroke="none")
    (lx, ly), lr = lamp_side(P)
    r.poly(rect(lx - 7, ly - lr, lx + 3, ly + lr), "$lamp", stroke="none")
    w, bw = P["W"] / 2, P["Wb"] / 2
    r.draw("front")
    fcab = fillet([(-w + 2, -sill), (-w, -P["cab"]), (w, -P["cab"]), (w - 2, -sill)], [3, 6, 6, 3])
    shaded(r, fcab, "body", (-w, 10), (w + 8, -P["cab"] * 0.5))
    shaded(r, rect(-w + 8, -P["cab"] + 11, w - 8, P["belt"] + 2), "window", (-w + 10, P["belt"] + 14),
           (w + 4, -P["cab"] + 14), stroke="none")
    pts, lr = lamp_front(P)
    for x, y in pts:
        r.poly(rect(x - lr, y - lr * 0.8, x + lr, y + lr * 0.8), "$lamp", stroke="none")
    r.poly(rect(-18, pts[0][1] - 11, 18, pts[0][1] + 5), "$frame", stroke="none")
    r.poly(rect(-w + 4, -sill - 10, w - 4, -sill), "$metal", stroke="none")
    r.draw()

    part(r, J, "trailer")
    r.poly(rect(-hx + 10, F - 4, P["leg"] + 10, F + 10), "$frame")
    box = fillet(rect(-hx, -H, tf, F), [5, 5, 3, 3])
    shaded(r, box, "cargo", (tf - 120, F + 6), (tf + 8, -H + 26))
    band = clip(box, rect(-hx - 5, F - 14, tf + 5, F + 5))
    shaded(r, band, "body", (tf - 120, F + 6), (tf + 8, -H + 26), stroke="none")
    r.poly(rect(-hx + 4, F - 31, -hx + 14, F - 18), "$tail", stroke="none")
    r.draw("front")
    shaded(r, fillet(rect(-bw, -H, bw, F), [5, 5, 3, 3]), "cargo", (0, -H * 0.54), (bw + 2, -H + 6))
    r.draw()

    part(r, J, "legs")
    r.poly(rect(P["leg"] - 5, F, P["leg"] + 5, F + P["leg0"]), "$metal").draw("front").draw()
    for k in (1, 2, 3, 4):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(x, y, R, "$tyre").circle(x, y, R * 0.6, "$metal", stroke="none")
        r.poly(rect(x - 6.5, y - 4.9, x + 6.5, y + 4.9), "$metal.shade", stroke="none")
        front_wheel(r, P, k, 15, 1.5)
    part(r, J, "door")
    shaded(r, door_poly(P), "body", a, b, stroke="none")
    shaded(r, door_poly(P, 6), "window", a, b, stroke="none")
    r.poly(rect(P["d0"] + 6, P["belt"] + 4, P["d0"] + 18, P["belt"] + 13.6), "$body.shade", stroke="none")
    r.draw("front").draw()


def draw_professional(r, J, P):
    hx, H, F, tf, c0, sill, R = (P[k] for k in ("hx", "H", "F", "tf", "c0", "sill", "R"))
    part(r, J, "body")
    r.poly(tractor_frame(P), "$frame")
    r.poly(fillet(rect(tf - 5, -H + 24, c0 + 6, F + 12), 1), "$frame")
    r.rrect(P["x3"] + R + 5, F + 10, 26, 14, 3, "$metal")
    cab = fillet(cab_corners(P), [2, 2, 3, 6, 5, 5, 3])
    r.poly(cab, "$body")
    inside(r, cab, rect(c0 - 5, -sill - 9, hx + 5, 0), "$body.shade")
    r.poly([(c0 + 13, -H + 9), (c0 + 17, -H + 9), (hx - 26, -P["cab"] + 4), (hx - 32, -P["cab"] + 4)],
           "$body.light", stroke="none")
    inside(r, cab, disc(P["x4"], -R, R + 3.5, 36), "$frame")
    r.rrect(c0 + 9, -P["cab"] + 15, 9, 20, 2, "$window")
    r.poly(doorway(P), "$interior", stroke="none")
    (lx, ly), lr = lamp_side(P)
    r.poly(rect(lx - 4, ly - lr, lx + 5, ly + lr), "$lamp")
    r.rrect(hx - 11, -sill - 7, 12, 7, 2, "$metal")
    r.poly([(hx - 14, -P["cab"] + 6), (hx - 3, -P["cab"] + 8), (hx - 3, -P["cab"] + 13), (hx - 9, -P["cab"] + 13)],
           "$frame")
    w, b = P["W"] / 2, P["Wb"] / 2
    r.draw("front")
    for s in (-1, 1):
        r.poly(rect(s * (w - 2), -P["cab"] + 16, s * (w + 7), -P["cab"] + 38), "$frame")
    fcab = fillet([(-w + 1, -sill), (-w, -P["cab"]), (w, -P["cab"]), (w - 1, -sill)], [3, 6, 6, 3])
    r.poly(fcab, "$body")
    inside(r, fcab, rect(-w - 5, -sill - 9, w + 5, 0), "$body.shade")
    r.poly(fillet(rect(-w + 6, -P["cab"] + 14, w - 6, P["belt"] + 3), 3), "$window")
    r.poly([(-w + 15, -P["cab"] + 17), (-w + 22, -P["cab"] + 17), (-w + 15, P["belt"] - 1), (-w + 9, P["belt"] - 1)],
           "#ffffff", stroke="none", opacity=0.7)
    r.poly(rect(-w + 5, -P["cab"] + 9, w - 5, -P["cab"] + 14), "$frame")
    pts, lr = lamp_front(P)
    for x, y in pts:
        r.rrect(x - lr, y - lr * 0.7, 2 * lr, 1.4 * lr, 1.5, "$lamp")
    r.rrect(-19, pts[0][1] - 19, 38, 23, 2, "$frame")
    for i in (0, 1):
        r.rrect(-15, pts[0][1] - 14 + 8 * i, 30, 4.5, 1, "$metal", stroke="none")
    r.rrect(-w + 1, -sill - 7, 2 * w - 2, 8, 2, "$metal")
    r.draw()

    part(r, J, "trailer")
    r.poly(rect(-hx + 8, F - 3, P["leg"] + 10, F + 8), "$frame")
    r.rrect(P["x2"] + R + 8, F + 13, P["leg"] - P["x2"] - R - 22, 6, 1, "$metal")
    for x in (P["x2"] + R + 16, P["leg"] - 26):
        r.poly(rect(x, F + 5, x + 5, F + 14), "$frame")
    box = fillet(rect(-hx, -H, tf, F), [3, 3, 1.5, 1.5])
    r.poly(box, "$cargo")
    inside(r, box, rect(-hx - 5, F - 22, tf + 5, F - 10), "$cargo.shade")
    inside(r, box, rect(tf - 7, -H - 5, tf + 5, F - 10), "$cargo.shade")
    r.poly(clip(box, rect(-hx - 5, F - 11, tf + 5, F + 5)), "$body")
    r.rrect(-hx + 14, -H + 7, 84, 5, 2.5, "#ffffff", stroke="none")
    r.poly(rect(-hx, F - 24, -hx + 6, F - 12), "$tail")
    r.draw("front")
    fbox = fillet(rect(-b, -H, b, F), [3, 3, 1.5, 1.5])
    r.poly(fbox, "$cargo")
    inside(r, fbox, rect(b - 8, -H - 5, b + 5, F), "$cargo.shade")
    r.draw()

    part(r, J, "legs")
    r.poly(rect(P["leg"] - 3.5, F, P["leg"] + 3.5, F + P["leg0"]), "$metal").draw("front").draw()
    for k in (1, 2, 3, 4):
        x, y = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(x, y, R, "$tyre").circle(x, y, R * 0.58, "$metal")
        for i in range(3):
            t = math.radians(90 + 120 * i)
            r.circle(x + 5 * math.cos(t), y - 5 * math.sin(t), 2.6, "$metal.shade", stroke="none")
        front_wheel(r, P, k, 14, 2)
    part(r, J, "door")
    d = door_poly(P)
    r.poly(d, "$body", stroke="none")
    inside(r, d, rect(P["d0"], P["belt"], P["d0"] + 5.2, 0), "$body.shade")
    win = door_poly(P, 5)
    r.poly(win, "$window")
    x0, y0 = win[1]
    r.poly([(x0 + 8, y0 + 3), (x0 + 13, y0 + 3), (x0 + 8, P["belt"] - 3), (x0 + 3, P["belt"] - 3)], "#ffffff",
           stroke="none", opacity=0.7)
    r.rrect(P["d0"] + 9, P["belt"] + 5, 11, 5.2, 1.5, "$body.shade", stroke="none")
    r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#5cc46a", "cargo": "#fff3dc", "frame": "#5d636e", "window": "#bfe3ff", "tyre": "#555a63",
                "metal": "#c8d0da", "lamp": "#ffd23f", "tail": "#e8443a", "interior": "#3d4250", "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "cargo": "#fbf3e2", "frame": "#5d636e", "window": "#bfe3ff", "tyre": "#575d68",
               "metal": "#b8c4d2", "lamp": "#ffd23f", "tail": "#e8443a", "interior": "#3d4250", "line": "#2f7039"},
    "professional": {"body": "#4e9a58", "cargo": "#f8efdc", "frame": "#5d636e", "window": "#a9cbe8",
                     "tyre": "#555a63", "metal": "#c4cad1", "lamp": "#e2b843", "tail": "#c94a3f",
                     "interior": "#3d4250", "line": "#234a29"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#1f4f99"),
             "professional": ("#3a7cc4", "#1d3d62")},
}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a short pillowy cream trailer, a bubble cab and big chunky wheels, round lamps",
        "simple": "straight blocks with small corners and one straight shade cut on trailer and cab",
        "professional": "a real-ratio lorry with side guard, fuel tank, sleeper window, sun visor and glass gloss"}


def build(style: str) -> Rig:
    """One style of the articulated lorry: the shared skeleton and metadata, that style's drawing, views, states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Articulated lorry", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "text")
    zs = {"trailer": -3, "legs": -4, "door": 1}
    r.view("front", {p: {"swap": "front", "z": zs.get(p, 0 if p == "body" else -1)} for p in SKELETON if p != "text"})
    dx, dy = r.ground()

    gone = P["tf"] - P["rail"] + 16
    turn = round(math.degrees(gone / P["R"]), 1)
    rest = {"body": {"x": 0}, "trailer": {"x": 0}, "legs": {"scale_y": 1}, "wheel_3": {"rotate": 0},
            "wheel_4": {"rotate": 0}, "door": {"swap": "plain", "scale_x": 1}}
    away = {**rest, "body": {"x": in_px(gone)}, "trailer": {"x": in_px(-gone)},
            "legs": {"scale_y": round((-P["F"] - 2) / (P["leg0"] - 2), 3)}, "wheel_3": {"rotate": turn},
            "wheel_4": {"rotate": turn}}
    r.state("off", rest)
    r.state("on", rest)
    r.state("open", {**rest, "door": {"swap": "plain", "scale_x": 0.22}})
    r.state("uncoupled", away)
    for st in ("off", "on", "open", "uncoupled"):
        r.state(f"{st}@front", {**rest, "door": {"swap": "front", "scale_x": 1}})
    (lx, ly), lr = lamp_side(P)
    r.glow((lx + dx, ly + dy), lr * 2.0, GLOW[style], states=("on",), rays=0, parent="body", z=2)
    pts, flr = lamp_front(P)
    halos = []
    for x, y in pts:
        r.glow((x + dx, y + dy), flr * 1.3, GLOW[style], states=("on",), rays=0, parent="body", view="front")
        drawn = next(q for q in r.data["parts"] if q["id"] == "glow")["swaps"]["on@front"]["shapes"]
        halos += list(drawn)
        drawn[:] = halos
    r.data["views"]["front"]["glow"]["joint_x"] = dx  # both lamps flicker about the middle
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    wide, high = P["tf"] + P["hx"] - 50, P["H"] + P["F"] - 34
    r.data["description"] = (
        f"{style.capitalize()} articulated lorry (semi truck), side view facing right: {LOOK[style]}; green cab, long "
        "cream trailer with a green band, colour variants red / blue; front view; drives with rolling wheels "
        "(wheel_1 / wheel_2 trailer, wheel_3 drive axle, wheel_4 steering). Parts trailer (pivot on the coupling) "
        "and door (cab door). States off (rest) / on (headlamps lit and glowing) / open (the cab door swings out) / "
        "uncoupled (the tractor pulls clear, the trailer stays on its landing legs). Part text = the centre of the "
        f"trailer side for a company name (box about {wide:g} x {high:g} px, side view).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "articulated_lorry"),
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
        sheet.save(os.path.join(a.out, f"articulated_lorry-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
