#!/usr/bin/env python3
""""delivery truck" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: cargo box + chassis rail + cab, one silhouette) + wheel_1 (rear) / wheel_2 (front) on
  their axles (vehicle_wheeled: drive rolls them) + door (the cab door, pivot on its front hinge), the same in
  every style;
- ``PROPS``: proportions per style (length, box / cab heights, wheel size, axles, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (side view + the front view as swaps);
- ``build(style)``: skeleton + drawing + metadata + states off / on (headlamps glow) / open (cab door swung out)
  + colour variants red / blue (the cab).

    python scripts/dev/assets/items/delivery_truck.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/delivery_truck.py --style simple --save

The look in every style: a box truck facing right, a tall cream cargo box behind a lower orange cab, the box
floor over the rear wheels on a dark chassis rail, a cab-colour stripe along the box foot, pale blue cab glass.
Styles differ by shape language: rounded = soft toy blobs with chunky wheels in front, flat with a lower shade
band; simple = crisp blocks with small corners, cut wheel arches, one straight-chord shade; professional =
real-ratio truck with panel creases, marker lamps, a lower shade band and glass gloss.

Rig coords: facing right, y down, ground at y 0, x 0 under the middle; light from the top left.
Real size about 3.2 m tall, 6.5 m long, 2.4 m wide (a light box truck); w / d follow each style's drawing.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, _glow_shapes, bounds, clip, fillet, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="delivery_truck", name="delivery truck", emoji="1F69A", group="travel_places",
            subgroup="transport-ground", tags=["delivery truck", "truck", "lorry", "box truck", "van", "delivery",
                                               "parcel", "vehicle", "transport", "road"],
            kind="vehicle", template="vehicle_wheeled", drawn="side", main="body", tier=1,
            aliases=["box truck", "lorry", "delivery van", "parcel truck"])
H_CM = 320

# part id: (parent, z, std). Wheels behind the body in simple / professional (arches cut in the outline);
# rounded sets them in front (chunky toy wheels over the hull). The door hangs on its front hinge over the
# cab.
SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "door": ("body", 1, "door")}

PROPS = {
    "rounded": {"style": "rounded", "L": 240, "H": 140, "floor": -60, "boxf": 30, "cab0": 22, "cab": 100, "wst": 72, "hood_x": 100,
                "hood": -60, "R": 25, "xr": -64, "xf": 78, "sill": 18, "W": 104, "Wb": 116},
    "simple": {"style": "simple", "L": 250, "H": 132, "floor": -52, "boxf": 34, "cab0": 38, "cab": 92, "wst": 78, "hood_x": 104,
               "hood": -56, "R": 21, "xr": -70, "xf": 86, "sill": 14, "W": 98, "Wb": 108},
    "professional": {"style": "professional", "L": 262, "H": 124, "floor": -46, "boxf": 38, "cab0": 42, "cab": 86, "wst": 86,
                     "hood_x": 110, "hood": -52, "R": 19, "xr": -76, "xf": 92, "sill": 12, "W": 92, "Wb": 102},
}


ARCH = {"simple": -1, "professional": -1}


def joints(P):
    d = door_poly(P, 5, ARCH.get(P.get("style")))
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (P["xr"], -P["R"]), "wheel_2": (P["xf"], -P["R"]),
            "door": (max(x for x, _ in d), (min(y for _, y in d) + max(y for _, y in d)) / 2)}


def part(r, J, pid, z=None):
    parent, z0, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z0 if z is None else z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def pieces(hull, window):
    got = clip(hull, window)
    return split_pieces(got) if got else []


def slope_x(P, y):
    """x of the windshield line (wst, -cab) -> (hood_x, hood) at height y."""
    k = (y - (-P["cab"])) / (P["hood"] - (-P["cab"]))
    return P["wst"] + (P["hood_x"] - P["wst"]) * k


def cab_corners(P):
    """The cab side: rear bottom -> rear top -> roof -> windshield -> hood -> nose -> front bottom."""
    hx, cab, sill = P["L"] / 2, P["cab"], P["sill"]
    return [(P["cab0"], -sill), (P["cab0"], -cab), (P["wst"], -cab), (P["hood_x"], P["hood"]),
            (hx - 3, P["hood"] + 4), (hx, -sill - 6), (hx - 3, -sill)]


def arch_cut(pts, cx, R, y0, gap=3, step=20):
    """A closed outline whose bottom line runs front -> rear at its end, with an arch cut round a wheel at cx."""
    ar = R + gap
    arc = [(cx + ar * math.cos(math.radians(t)), -R - ar * math.sin(math.radians(t))) for t in range(0, 181, step)]
    return list(pts) + [(cx + ar, y0)] + [p for p in arc if p[1] < y0] + [(cx - ar, y0)]


def rail_poly(P, gap=3, step=20):
    """The chassis rail under the box: from the box rear to under the cab, rear arch cut."""
    hx, R = P["L"] / 2, P["R"]
    y0, y1 = P["floor"] + 2, P["floor"] + 12
    top = [(-hx + 10, y1), (-hx + 10, y0), (P["cab0"] + 12, y0), (P["cab0"] + 12, y1)]
    return arch_cut(top, P["xr"], R, y1, gap, step)


def door_poly(P, inset=5, arch=None):
    """The cab door: back from the cab rear, up to the roof inset, its front edge under the windshield line;
    ``arch`` = the wheel-arch gap: the door's foot follows the front arch (2 px clear) so the wheel shows."""
    top, bot = -P["cab"] + inset, -P["sill"] - 3
    x0 = P["cab0"] + inset
    x1 = slope_x(P, P["hood"]) - 4
    foot = [(x1, bot), (x0, bot)]
    if arch is not None:
        ar, R, xf = P["R"] + arch + 2, P["R"], P["xf"]
        xs = [x1 - i * 2.0 for i in range(int((x1 - x0) / 2.0) + 1)] + [x0]
        foot = []
        for x in xs:
            dx = x - xf
            y = bot if abs(dx) >= ar else min(bot, -R - math.sqrt(ar * ar - dx * dx))
            foot.append((round(x, 2), round(y, 2)))
    return [(x0, top), (min(slope_x(P, top) - 4, x1), top), (x1, P["hood"])] + foot


def window_poly(P, inset=5, pad=5):
    top = -P["cab"] + inset + pad
    belt = P["hood"] - 3
    x0 = P["cab0"] + inset + pad
    return [(x0, top), (slope_x(P, top) - 4 - pad, top), (slope_x(P, belt) - 4 - pad, belt), (x0, belt)]


def lamp_side(P):
    """Headlamp centre and radius (side view)."""
    return (P["L"] / 2 - 6, P["hood"] + 13), 5.5


def lamp_front(P):
    w2 = P["W"] / 2
    y = -P["sill"] - 20
    return [(-w2 + 12, y), (w2 - 12, y)], 6.0


def draw_rounded(r, J, P):
    hx, H, sill, W, Wb = P["L"] / 2, P["H"], P["sill"], P["W"], P["Wb"]
    part(r, J, "body")
    box = soft(rect(-hx, -H, P["boxf"], P["floor"]), [14, 14, 10, 12], count=64)
    r.poly(box, "$cargo", smooth=True)
    for pc in pieces(box, rect(-hx - 5, P["floor"] - 16, P["boxf"] + 5, P["floor"] + 5)):
        r.poly(pc, "$body", stroke="none")
    for pc in pieces(box, rect(-hx - 5, -H - 5, -hx + 14, P["floor"] - 16)):
        r.poly(pc, "$cargo.shade", stroke="none")
    r.poly(soft(rect(-hx + 10, P["floor"] - 4, P["cab0"] + 20, P["floor"] + 12), 7, count=36), "$frame",
           smooth=True)
    cab = soft(cab_corners(P), [10, 16, 10, 12, 12, 10, 8], count=72)
    r.poly(cab, "$body", smooth=True)
    for pc in pieces(cab, rect(P["cab0"] - 5, -sill - 14, hx + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(soft(door_poly(P, 6), 3, count=24), "$interior", stroke="none", smooth=True)
    (lx, ly), lr = lamp_side(P)
    r.ellipse(lx, ly, lr * 0.8, lr * 1.1, "$lamp", stroke="none")
    r.ellipse(-hx + 6, P["floor"] - 22, 3.5, 6.5, "$tail", stroke="none")
    r.poly(soft(rect(hx - 16, -sill - 10, hx + 2, -sill + 2), 5, count=20), "$metal", smooth=True)
    w2, b2 = W / 2, Wb / 2
    r.draw("front")
    fbox = soft(rect(-b2, -H, b2, -P["cab"] + 10), [14, 14, 4, 4], count=48)
    r.poly(fbox, "$cargo", smooth=True)
    fcab = soft([(-w2 + 4, -sill), (-w2, -P["cab"]), (w2, -P["cab"]), (w2 - 4, -sill)], [8, 14, 14, 8], count=56)
    r.poly(fcab, "$body", smooth=True)
    for pc in pieces(fcab, rect(-w2 - 5, -sill - 12, w2 + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(soft(rect(-w2 + 9, -P["cab"] + 7, w2 - 9, P["hood"] - 2), 7, count=32), "$window", stroke="none",
           smooth=True)
    (a, b), lr = lamp_front(P)
    r.ellipse(a[0], a[1], lr, lr * 0.85, "$lamp", stroke="none").ellipse(b[0], b[1], lr, lr * 0.85, "$lamp",
                                                                        stroke="none")
    r.poly(soft(rect(-16, a[1] - 6, 16, a[1] + 6), 4, count=24), "$grille", stroke="none", smooth=True)
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        R = P["R"]
        part(r, J, f"wheel_{k}", z=2)
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$metal", stroke="none")
        r.capsule([wx - R * 0.34, wy], [wx + R * 0.34, wy], R * 0.13, R * 0.13, "$metal.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 16)
        r.draw("front").rrect(fx - 8, -sill - 4, 16, sill + 4, 5, "$tyre").draw()
    door(r, J, P, "rounded")


def chord(P):
    """The cab's shade chord (cab and door share it): the lower right of the cab."""
    return (P["cab0"] + 16, 6), (P["L"] / 2 + 10, P["hood"] - 16)


def box_chord(P):
    return (P["boxf"] - 90, P["floor"] + 6), (P["boxf"] + 8, -P["H"] + 28)


def chord_fill(r, pts, slot, a, b):
    lit, dark = shade_split(pts, a, b, least=6)
    r.poly(lit or pts, f"${slot}", stroke="none")
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, f"${slot}.shade", stroke="none")


def draw_simple(r, J, P):
    hx, H, sill, W, Wb = P["L"] / 2, P["H"], P["sill"], P["W"], P["Wb"]
    a, b = chord(P)
    part(r, J, "body")
    box = fillet(rect(-hx, -H, P["boxf"], P["floor"]), [5, 5, 3, 3])
    r.poly(box, "$cargo")
    _, dark = shade_split(box, *box_chord(P), least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$cargo.shade", stroke="none")
    for pc in pieces(box, rect(-hx - 5, P["floor"] - 12, P["boxf"] + 5, P["floor"] + 5)):
        r.poly(pc, "$body", stroke="none")
    r.poly(rail_poly(P, gap=ARCH["simple"], step=30), "$frame")
    cab = fillet(arch_cut(cab_corners(P), P["xf"], P["R"], -sill, gap=ARCH["simple"], step=30), [3, 5, 4, 4, 4, 3, 2] + [0] * 20)
    r.poly(cab, "$body")
    _, dark = shade_split(cab, a, b, least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(door_poly(P, 6, ARCH["simple"]), "$interior", stroke="none")
    (lx, ly), lr = lamp_side(P)
    r.poly(rect(lx - 4, ly - lr, lx + 3, ly + lr), "$lamp", stroke="none")
    r.poly(rect(-hx + 3, P["floor"] - 28, -hx + 10, P["floor"] - 16), "$tail", stroke="none")
    r.poly(rect(hx - 14, -sill - 8, hx - 2, -sill), "$metal", stroke="none")
    w2, b2 = W / 2, Wb / 2
    r.draw("front")
    fbox = fillet(rect(-b2, -H, b2, -P["cab"] + 8), [5, 5, 0, 0])
    r.poly(fbox, "$cargo")
    _, dark = shade_split(fbox, (-b2 * 0.2, -P["cab"] + 30), (b2 + 8, -H * 0.95), least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$cargo.shade", stroke="none")
    fcab = fillet([(-w2 + 3, -sill), (-w2, -P["cab"]), (w2, -P["cab"]), (w2 - 3, -sill)], [3, 5, 5, 3])
    r.poly(fcab, "$body")
    _, dark = shade_split(fcab, (-w2, 8), (w2 + 8, -P["cab"] * 0.55), least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$body.shade", stroke="none")
    chord_fill(r, rect(-w2 + 8, -P["cab"] + 6, w2 - 8, P["hood"] - 2), "window", (-w2, P["hood"] + 4),
               (w2 + 4, -P["cab"] + 2))
    (pa, pb), lr = lamp_front(P)
    for (cx, cy) in (pa, pb):
        r.poly(rect(cx - lr, cy - lr * 0.75, cx + lr, cy + lr * 0.75), "$lamp", stroke="none")
    r.poly(rect(-15, pa[1] - 6, 15, pa[1] + 6), "$grille", stroke="none")
    r.poly(rect(-w2 + 3, -sill - 8, w2 - 3, -sill), "$metal", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        R = P["R"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$metal", stroke="none")
        r.rrect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, 0.5, "$metal.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, 0.5, "$metal.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 13)
        r.draw("front").rrect(fx - 7, -sill - 2, 14, sill + 2, 1.5, "$tyre").draw()
    door(r, J, P, "simple")


def draw_professional(r, J, P):
    hx, H, sill, W, Wb = P["L"] / 2, P["H"], P["sill"], P["W"], P["Wb"]
    part(r, J, "body")
    box = fillet(rect(-hx, -H, P["boxf"], P["floor"]), [3, 3, 2, 2])
    r.poly(box, "$cargo")
    for pc in pieces(box, rect(-hx - 5, P["floor"] - 10, P["boxf"] + 5, P["floor"] + 5)):
        r.poly(pc, "$body")
    for pc in pieces(box, rect(-hx - 5, -H - 5, P["boxf"] + 5, -H + 4)):
        r.poly(pc, "$cargo.light", stroke="none")
    for pc in pieces(box, rect(-hx - 5, P["floor"] - 22, P["boxf"] + 5, P["floor"] - 10)):
        r.poly(pc, "$cargo.shade", stroke="none")
    for pc in pieces(box, rect(-hx - 5, -H + 4, -hx + 5, P["floor"] - 22)):
        r.poly(pc, "$cargo.shade", stroke="none")
    for x in (-hx + 6, P["boxf"] - 6):
        r.rrect(x - 3, P["floor"] - 30, 6, 4, 1, "$tail")
    r.poly(rail_poly(P, gap=ARCH["professional"], step=20), "$frame")
    r.rrect(-14, P["floor"] + 9, 26, 13, 3, "$metal")
    cab = fillet(arch_cut(cab_corners(P), P["xf"], P["R"], -sill, gap=ARCH["professional"], step=20), [2, 4, 3, 3, 3, 2, 2] + [0] * 20)
    r.poly(cab, "$body")
    for pc in pieces(cab, rect(P["cab0"] - 5, -sill - 12, hx + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    for pc in pieces(cab, rect(P["cab0"] - 5, -P["cab"] - 5, P["cab0"] + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(door_poly(P, 5, ARCH["professional"]), "$interior", stroke="none")
    (lx, ly), lr = lamp_side(P)
    r.poly(rect(lx - 3, ly - lr, lx + 4, ly + lr), "$lamp")
    r.poly(rect(-hx + 1.5, P["floor"] - 28, -hx + 6, P["floor"] - 16), "$tail")
    r.rrect(hx - 15, -sill - 8, 15, 8, 2, "$metal")
    r.rrect(-hx - 2, P["floor"] - 2, 14, 7, 1.5, "$metal")
    mx = slope_x(P, -P["cab"] + 20)
    r.poly([(mx - 4, -P["cab"] + 12), (mx + 7, -P["cab"] + 12), (mx + 7, -P["cab"] + 30), (mx + 3, -P["cab"] + 30),
            (mx + 3, -P["cab"] + 16), (mx - 4, -P["cab"] + 16)], "$frame")
    w2, b2 = W / 2, Wb / 2
    r.draw("front")
    fbox = fillet(rect(-b2, -H, b2, -P["cab"] + 6), [3, 3, 0, 0])
    r.poly(fbox, "$cargo")
    for pc in pieces(fbox, rect(-b2 - 5, -H - 5, b2 + 5, -H + 4)):
        r.poly(pc, "$cargo.light", stroke="none")
    for pc in pieces(fbox, rect(b2 - 10, -H + 4, b2 + 5, -P["cab"] + 8)):
        r.poly(pc, "$cargo.shade", stroke="none")
    fcab = fillet([(-w2 + 2, -sill), (-w2, -P["cab"]), (w2, -P["cab"]), (w2 - 2, -sill)], [2, 4, 4, 2])
    r.poly(fcab, "$body")
    for pc in pieces(fcab, rect(-w2 - 5, -sill - 12, w2 + 5, -sill + 5)):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(rect(-w2 + 7, -P["cab"] + 5, w2 - 7, P["hood"] - 2), "$window")
    r.poly([(-w2 + 15, -P["cab"] + 7), (-w2 + 21, -P["cab"] + 7), (-w2 + 13, P["hood"] - 5),
            (-w2 + 9, P["hood"] - 5)], "#ffffff", stroke="none", opacity=0.7)
    (pa, pb), lr = lamp_front(P)
    for (cx, cy) in (pa, pb):
        r.rrect(cx - lr, cy - lr * 0.7, lr * 2, lr * 1.4, 1.5, "$lamp")
    r.rrect(-15, pa[1] - 6, 30, 12, 1.5, "$grille")
    r.rrect(-w2 + 1, -sill - 8, W - 2, 8, 2, "$metal")
    r.rrect(-8, -sill - 7, 16, 5, 1, "$plate")
    for s in (-1, 1):
        r.poly(rect(s * (w2 + 1), -P["cab"] + 14, s * (w2 + 7), -P["cab"] + 32), "$frame")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        R = P["R"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.56, "$metal")
        for i in range(5):
            t = math.radians(90 + 72 * i)
            r.circle(wx + R * 0.32 * math.cos(t), wy - R * 0.32 * math.sin(t), R * 0.09, "$metal.shade",
                     stroke="none")
        r.circle(wx, wy, R * 0.16, "$metal.shade", stroke="none")
        r.ellipse(wx - R * 0.18, wy - R * 0.3, R * 0.2, R * 0.09, "#ffffff", rotate=-30, stroke="none",
                  opacity=0.8)
        fx = (-1 if k == 1 else 1) * (w2 - 12)
        r.draw("front").rrect(fx - 7, -sill - 2, 14, sill + 2, 2, "$tyre").draw()
    door(r, J, P, "professional")


def door(r, J, P, style):
    """The cab door on its front hinge: the panel (cab colour, its own shade), the side window, a handle. The
    state open squashes it towards the hinge (scale_x) and shows the dark doorway drawn under it on the body."""
    part(r, J, "door")
    d = door_poly(P, 6 if style != "professional" else 5, ARCH.get(style))
    win = window_poly(P, 6 if style != "professional" else 5, 5 if style != "professional" else 4)
    hy = P["hood"] + 8
    hx0 = d[0][0] + 6
    if style == "rounded":
        r.poly(d, "$body", stroke="none")
        for pc in pieces(d, rect(d[0][0] - 2, -P["sill"] - 14, d[2][0] + 2, -P["sill"] + 2)):
            r.poly(pc, "$body.shade", stroke="none")
        r.poly(soft(win, 5, count=28), "$window", stroke="none", smooth=True)
        r.poly(soft(rect(hx0, hy, hx0 + 13, hy + 7), 3, count=16), "$body.shade", stroke="none", smooth=True)
    elif style == "simple":
        a, b = chord(P)
        chord_fill(r, d, "body", a, b)
        chord_fill(r, win, "window", a, b)
        r.poly(rect(hx0, hy, hx0 + 11, hy + 7), "$body.shade", stroke="none")
    else:
        r.poly(d, "$body", stroke="none")
        for pc in pieces(d, rect(d[0][0] - 2, -P["sill"] - 12, d[2][0] + 2, -P["sill"] + 2)):
            r.poly(pc, "$body.shade", stroke="none")
        r.poly(win, "$window")
        w = win
        r.poly([(w[1][0] - 9, w[1][1] + 2), (w[1][0] - 5, w[1][1] + 2), (w[2][0] - 12, w[2][1] - 3),
                (w[2][0] - 16, w[2][1] - 3)], "#ffffff", stroke="none", opacity=0.7)
        r.rrect(hx0, hy, 10, 3.4, 1.2, "$body.shade", stroke="none")
    r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#ff7a2e", "cargo": "#fff3dc", "frame": "#5d636e", "window": "#bfe3ff", "tyre": "#555a63",
                "metal": "#c8d0da", "lamp": "#ffd23f", "tail": "#e8443a", "grille": "#5d636e",
                "interior": "#3d4250", "line": "#5a2410"},
    "simple": {"body": "#ff9a2e", "cargo": "#fbf3e2", "frame": "#5d636e", "window": "#bfe3ff", "tyre": "#575d68",
               "metal": "#b8c4d2", "lamp": "#ffd23f", "tail": "#e8443a", "grille": "#5d636e", "interior": "#3d4250",
               "line": "#8a4a14"},
    "professional": {"body": "#d9843a", "cargo": "#f8efdc", "frame": "#5d636e", "window": "#a9cbe8",
                     "tyre": "#555a63", "metal": "#c4cad1", "lamp": "#e2b843", "tail": "#c94a3f",
                     "grille": "#5d636e", "plate": "#f8efdc", "interior": "#3d4250", "line": "#5a3418"},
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
LOOK = {"rounded": "a pillowy cream box and a bubble cab with chunky wheels set in front, round lamps",
        "simple": "crisp blocks with small corners, cut wheel arches and one straight shade cut",
        "professional": "a real-ratio box truck with panel creases, marker lamps, a fuel tank, a mirror, a lower "
                        "shade band and glass gloss"}


def build(style: str) -> Rig:
    """One style of the delivery truck: the shared skeleton and metadata, that style's drawing, views, states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Delivery truck", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": -1}, "door": {"swap": "front"}})
    dx, dy = r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    ppc = (y1 - y0) / H_CM
    r.asset(size_cm={"h": H_CM, "w": round((x1 - x0) / ppc), "d": round(P["Wb"] / ppc)})
    r.state("off", {"door": {"swap": "plain", "scale_x": 1}})
    r.state("on", {"door": {"swap": "plain", "scale_x": 1}})
    r.state("open", {"door": {"swap": "plain", "scale_x": 0.22}})
    for st in ("off", "on", "open"):
        r.state(f"{st}@front", {"door": {"swap": "front", "scale_x": 1}})
    (lx, ly), lr = lamp_side(P)
    r.glow((lx + dx, ly + dy), lr * 1.6, GLOW[style], states=("on",), rays=0, parent="body", z=4)
    (pa, pb), flr = lamp_front(P)
    r.glow((pa[0] + dx, pa[1] + dy), flr * 1.6, GLOW[style], states=("on",), rays=0, view="front", z=4)
    g = next(q for q in r.data["parts"] if q["id"] == "glow")
    g["swaps"]["on@front"]["shapes"] += _glow_shapes(pb[0] + dx, pb[1] + dy, flr * 1.6, GLOW[style], 0)
    r.data["views"]["front"]["glow"]["joint_x"] = dx  # both lamps flicker about the middle
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (
        f"{style.capitalize()} delivery (box) truck, side view facing right: {LOOK[style]}; orange cab, cream cargo "
        "box with an orange stripe, colour variants red / blue (the cab); front view; drives with rolling wheels "
        "(wheel_1 rear, wheel_2 front). States off (rest) / on (headlamps lit and glowing, flicker wavers them) / "
        "open (the cab door, part door on its front hinge, swings out and shows the dark doorway).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "delivery_truck"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"delivery_truck-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
