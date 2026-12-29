#!/usr/bin/env python3
"""high-speed train (the streamlined lead car) in every style (rounded, simple, professional) from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: hull, window ribbon, stripe, skirt with two dark wheel wells) + wheel_1 .. wheel_4
  (two bogies, rear to front, each joint at its axle) + door (slides back in state open) + coupler (the gangway
  bellows at the rear, where the next car joins);
- ``PROPS``: proportions per style; ``hull_<style>`` / ``draw_<style>``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states off / on / open.

    python scripts/dev/assets/items/high_speed_train.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/high_speed_train.py --style simple --save

Drawn side, facing right: a low, long white car whose roof runs down into a long pointed nose, a dark window ribbon,
a red stripe that widens over the nose. Front view: the nose head-on. Rig coords: y down, rail top at y 0, x 0 under
the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, fillet, in_px, shade_split, soft, spline  # noqa: E402

META = dict(id="high_speed_train", name="high-speed train", emoji="1F684", group="travel_places",
            subgroup="transport-ground",
            tags=["high-speed train", "express train", "train", "railway", "rail", "intercity", "fast", "transport",
                  "vehicle"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 390, "w": 1650, "d": 295}, drawn="side",
            main="body", tier=2, aliases=["express train", "fast train"])

SKELETON = {"body": (None, 0, "body"), "coupler": ("body", -2, None), "wheel_1": ("body", 2, "wheel_1"),
            "wheel_2": ("body", 2, "wheel_2"), "wheel_3": ("body", 2, "wheel_3"), "wheel_4": ("body", 2, "wheel_4"),
            "door": ("body", 1, "door")}

# rig px: X0 / X1 = rear wall / nose tip x, T = roof, B = skirt bottom, Nx = where the roof starts to fall, R =
# wheel radius, bogies = the two bogie centres, ws = half wheel spacing, rib = window ribbon top / bottom, win =
# windows top / bottom, stripe = stripe top / bottom, cab = side cab glass left x, chin = x where the red reaches
# the skirt, dx / dw = door left x / width, n = windows, hw = front half width, gx = front wheel |x|, lamp = side
# lamp centre
PROPS = {
    "rounded": {"X0": -205, "X1": 215, "T": -116, "B": -22, "Nx": 58, "R": 18, "bogies": (-138, 92), "ws": 23,
                "rib": (-98, -68), "win": (-93, -73), "stripe": (-58, -45), "cab": 92, "chin": 158, "dx": 40, "dw": 34,
                "n": 5, "hw": 46, "gx": 25, "lamp": (190, -48)},
    "simple": {"X0": -207, "X1": 215, "T": -110, "B": -18, "Nx": 58, "R": 14, "bogies": (-142, 98), "ws": 21,
               "rib": (-94, -66), "win": (-89, -71), "stripe": (-56, -44), "cab": 92, "chin": 160, "dx": 42, "dw": 31,
               "n": 5, "hw": 43, "gx": 24, "lamp": (190, -44)},
    "professional": {"X0": -212, "X1": 222, "T": -106, "B": -14, "Nx": 40, "R": 11, "bogies": (-150, 98), "ws": 20,
                     "rib": (-90, -64), "win": (-86, -68), "stripe": (-52, -43), "cab": 96, "chin": 165, "dx": 48,
                     "dw": 26, "n": 7, "hw": 41, "gx": 23, "lamp": (192, -41)},
}


def joints(P):
    (a, b), ws, R = P["bogies"], P["ws"], P["R"]
    return {"body": (0.0, 0.0), "coupler": (P["X0"], (P["T"] + P["B"]) / 2), "wheel_1": (a - ws, -R),
            "wheel_2": (a + ws, -R), "wheel_3": (b - ws, -R), "wheel_4": (b + ws, -R),
            "door": (P["dx"] + P["dw"] / 2, P["B"] - 12)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def nose(hull, P):
    """The hull's nose edge as (x, y) from the roof to the skirt, top down."""
    return sorted(([x, y] for x, y in hull if x >= P["Nx"] + 6), key=lambda p: p[1])


def nose_x(edge, y):
    """x of the nose edge at height y."""
    for (xa, ya), (xb, yb) in zip(edge, edge[1:]):
        if ya <= y <= yb and yb > ya:
            return xa + (xb - xa) * (y - ya) / (yb - ya)
    return edge[-1][0]


def stripe(hull, P, rear):
    """The red stripe: straight along the side, then widening down over the nose to the skirt."""
    a, b = P["stripe"]
    edge = nose(hull, P)
    tip = [p for p in edge if p[1] > a + 0.5]
    low = max(p[1] for p in tip)
    tip = [p for p in tip if p[1] < low - 0.2 or p[0] == max(q[0] for q in tip if q[1] >= low - 0.2)]
    return [[rear, a], [nose_x(edge, a), a], *tip, [P["chin"], P["B"]], [P["cab"] + 14, b], [rear, b]]


def cab_glass(hull, P, inset, top, bot):
    """The windscreen seen from the side: it follows the nose line, ``inset`` px inside it."""
    edge = nose(hull, P)
    ys = [top + (bot - top) * i / 4 for i in range(5)]
    return [[P["cab"], top], *[[nose_x(edge, y) - inset, y] for y in ys], [P["cab"], bot]]


def windows(P, gap):
    """Side window spans (x0, x1) between the rear wall and the door."""
    a, b = P["X0"] + 20, P["dx"] - gap * 1.4
    w = (b - a - gap * (P["n"] - 1)) / P["n"]
    return [(a + i * (w + gap), a + i * (w + gap) + w) for i in range(P["n"])]


def strip(hull, y0, y1, x0=-400, x1=400):
    return clip(hull, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])


def wells(P, pad, top):
    """Wheel well boxes (x, y, w, h) cut into the skirt round each wheel pair."""
    half = P["ws"] + P["R"] + pad
    return [(c - half, top, 2 * half, P["B"] - top) for c in P["bogies"]]


def frames(P):
    """Bogie frame bars (x, y, w, h) between each wheel pair's axles, reaching below the skirt."""
    return [(c - P["ws"], P["B"] - 8, 2 * P["ws"], 8 - P["B"] - P["R"] * 0.5) for c in P["bogies"]]


def hull_rounded(P):
    X0, X1, T, B = P["X0"], P["X1"], P["T"], P["B"]
    return soft([[X0, B], [X0, T], [P["Nx"], T], [150, -88], [X1, -46], [X1, B]], [12, 20, 60, 50, 17, 14], count=200)


def draw_rounded(r, J, P):
    X0, T, B, R = P["X0"], P["T"], P["B"], P["R"]
    hull = hull_rounded(P)
    part(r, J, "body")
    r.poly(hull, "$body", smooth=True)
    for x, y, w, h in frames(P):
        r.rrect(x, y, w, h, 6, "$bogie")
    r.poly(strip(hull, T - 2, T + 11), "$roof", stroke="none")
    r.poly(strip(hull, B - 12, B + 2), "$body.shade", stroke="none")
    r.poly(stripe(hull, P, X0), "$stripe", stroke="none")
    a, b = P["rib"]
    r.rrect(X0 + 13, a, P["dx"] - X0 - 19, b - a, 13, "$ribbon", stroke="none")
    for x0, x1 in windows(P, 12):
        r.rrect(x0, P["win"][0], x1 - x0, P["win"][1] - P["win"][0], 8, "$window", stroke="none")
    r.poly(soft(cab_glass(hull, P, 10, a - 2, b), [10, 5, 5, 5, 5, 8, 10], count=44), "$window", smooth=True,
           stroke="none")
    r.rrect(P["dx"], a - 4, P["dw"], B - 8 - a + 4, 9, "$ribbon", stroke="none")
    for x, y, w, h in wells(P, 3, B - 12):
        r.rrect(x, y, w, h, 7, "$bogie", stroke="none")
    lx, ly = P["lamp"]
    r.ellipse(lx, ly + 2, 8, 6.5, "$lamp", stroke="none")
    r.draw("front")
    hw = P["hw"]
    fh = soft([[-hw, B], [-hw, -76], [-hw + 14, T], [hw - 14, T], [hw, -76], [hw, B]], [16, 30, 26, 26, 30, 16],
              count=130)
    r.poly(fh, "$body", smooth=True)
    r.rrect(-hw + 8, B - 8, 2 * hw - 16, 14 - B - 8, 7, "$bogie")
    r.poly(strip(fh, T - 2, T + 9), "$roof", stroke="none")
    r.poly(strip(fh, P["stripe"][0], B + 2), "$stripe", stroke="none")
    r.poly(strip(fh, B - 9, B + 2), "$stripe.shade", stroke="none")
    r.poly(soft([[-24, a - 2], [24, a - 2], [34, b + 2], [-34, b + 2]], 9, count=40), "$window", smooth=True,
           stroke="none")
    r.ellipse(0, -47, 13, 8, "$body", stroke="none")
    for s in (-1, 1):
        r.ellipse(s * (hw - 15), ly + 3, 8, 6.5, "$lamp", stroke="none")
    r.draw()
    part(r, J, "coupler").rrect(X0 - 10, T + 20, 26, B - T - 32, 7, "$bogie")
    r.draw("front").draw()
    part(r, J, "door")
    r.rrect(P["dx"], a - 4, P["dw"], B - 8 - a + 4, 9, "$door")
    r.rrect(P["dx"] + 8, a + 3, P["dw"] - 16, 23, 7, "$window", stroke="none")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        hub = [[wx + R * 0.62 * math.cos(math.radians(d)), wy + R * 0.62 * math.sin(math.radians(d))]
               for d in (-90, 30, 150)]
        r.poly(soft(hub, 4, count=18), "$roof", smooth=True, stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * P["gx"] - 8, -18, 16, 18, 6, "$tyre")
        r.draw()


def hull_simple(P):
    X0, X1, T, B = P["X0"], P["X1"], P["T"], P["B"]
    return fillet([[X0, B], [X0, T], [P["Nx"], T], [118, -94], [172, -62], [X1, -36], [X1 - 5, B]],
                  [3, 5, 8, 8, 8, 6, 4])


def draw_simple(r, J, P):
    X0, X1, T, B, R = P["X0"], P["X1"], P["T"], P["B"], P["R"]
    hull = hull_simple(P)
    part(r, J, "body")
    r.poly(hull, "$body")
    for x, y, w, h in frames(P):
        r.rect(x, y, w, h, "$bogie", r=2)
    r.poly(strip(hull, T - 2, T + 11), "$roof", stroke="none")
    cut = ([X0 + 60, B + 1], [X1 + 1, -62])
    dark = shade_split(hull, *cut, least=11)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    red = stripe(hull, P, X0)
    r.poly(red, "$stripe", stroke="none")
    chin = clip(red, [[P["cab"] + 40, B + 1], [X1 + 1, -38], [X1 + 1, B + 1]])
    if chin:
        r.poly(chin, "$stripe.shade", stroke="none")
    a, b = P["rib"]
    r.rect(X0 + 13, a, P["dx"] - X0 - 18, b - a, "$ribbon", r=3, stroke="none")
    for x0, x1 in windows(P, 11):
        r.rect(x0, P["win"][0], x1 - x0, P["win"][1] - P["win"][0], "$window", r=2, stroke="none")
    r.poly(cab_glass(hull, P, 8, a, b), "$window", stroke="none")
    r.rect(P["dx"], a - 4, P["dw"], B - 6 - a + 4, "$ribbon", r=2, stroke="none")
    for x, y, w, h in wells(P, 4, B - 11):
        r.poly([[x + 6, y], [x + w - 6, y], [x + w, y + h], [x, y + h]], "$bogie", stroke="none")
    lx, ly = P["lamp"]
    r.poly([[lx - 11, ly - 5], [lx + 3, ly - 1], [lx + 9, ly + 7], [lx - 11, ly + 7]], "$lamp", stroke="none")
    r.draw("front")
    hw = P["hw"]
    fh = fillet([[-hw, B], [-hw, -64], [-hw + 13, T], [hw - 13, T], [hw, -64], [hw, B]], [4, 7, 6, 6, 7, 4])
    r.poly(fh, "$body")
    r.rect(-hw + 8, B - 6, 2 * hw - 16, 12 - B - 6, "$bogie", r=2)
    r.poly(strip(fh, T - 2, T + 9), "$roof", stroke="none")
    r.poly(strip(fh, P["stripe"][0], B + 2), "$stripe", stroke="none")
    dark = shade_split(strip(fh, P["stripe"][0], B + 2), [-hw * 0.2, B + 1], [hw + 1, -48], least=8)[1]
    if dark:
        r.poly(dark, "$stripe.shade", stroke="none")
    r.poly([[-21, a], [21, a], [31, b + 2], [-31, b + 2]], "$window", stroke="none")
    r.poly([[-14, P["stripe"][0]], [14, P["stripe"][0]], [7, -38], [-7, -38]], "$body", stroke="none")
    for s in (-1, 1):
        x = s * (hw - 14)
        r.poly([[x - 9 * s, ly + 7], [x - 7 * s, ly], [x + 8 * s, ly - 5], [x + 8 * s, ly + 5]], "$lamp",
               stroke="none")
    r.draw()
    part(r, J, "coupler").rect(X0 - 10, T + 18, 24, B - T - 28, "$bogie", r=2)
    r.draw("front").draw()
    part(r, J, "door")
    r.rect(P["dx"], a - 4, P["dw"], B - 6 - a + 4, "$door", r=3)
    r.rect(P["dx"] + 7, a + 3, P["dw"] - 14, 22, "$window", r=2, stroke="none")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        r.poly([[wx, wy - R * 0.62], [wx + R * 0.54, wy + R * 0.31], [wx - R * 0.54, wy + R * 0.31]], "$roof",
               stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rect((-1 if k == 1 else 1) * P["gx"] - 7, -15, 14, 15, "$tyre", r=2)
        r.draw()


def hull_professional(P):
    X0, X1, T, B = P["X0"], P["X1"], P["T"], P["B"]
    edge = spline([[P["Nx"], T], [84, T + 4], [128, -84], [172, -58], [206, -40], [X1, -27], [X1 - 3, B - 2]], per=7,
                  closed=False)
    return [[X0, B], [X0, T + 5], [X0 + 1.5, T + 1.5], [X0 + 5, T], *[list(p) for p in edge], [X1 - 9, B]]


def draw_professional(r, J, P):
    X0, X1, T, B, R = P["X0"], P["X1"], P["T"], P["B"], P["R"]
    hull = hull_professional(P)
    part(r, J, "body")
    r.poly(hull, "$body")
    for x, y, w, h in frames(P):
        r.rrect(x, y, w, h, 2, "$bogie")
    r.poly(strip(hull, T - 2, T + 7), "$roof")
    r.poly(strip(hull, B - 9, B + 2), "$body.shade", stroke="none")
    red = stripe(hull, P, X0)
    r.poly(red, "$stripe")
    chin = clip(red, [[P["chin"] - 22, B - 9], [X1 + 2, B - 9], [X1 + 2, B + 2], [P["chin"] - 22, B + 2]])
    if chin:
        r.poly(chin, "$stripe.shade", stroke="none")
    a, b = P["rib"]
    r.rrect(X0 + 10, a, P["dx"] - X0 - 14, b - a, 4, "$ribbon", stroke="none")
    for x0, x1 in windows(P, 7):
        r.rrect(x0, P["win"][0], x1 - x0, P["win"][1] - P["win"][0], 3, "$window", stroke="none")
    glass = cab_glass(hull, P, 9, a, b)
    r.poly(fillet(glass, [3, 2, 0, 0, 0, 3, 3]), "$window")
    r.poly([[P["cab"] + 6, a + 4], [P["cab"] + 17, a + 4], [P["cab"] + 12, b - 5], [P["cab"] + 6, b - 5]], "#ffffff",
           stroke="none", opacity=0.6)
    r.rrect(P["dx"], a - 4, P["dw"], B - 5 - a + 4, 2, "$ribbon", stroke="none")
    for x, y, w, h in wells(P, 4, B - 9):
        r.rrect(x, y, w, h, 3, "$bogie", stroke="none")
    lx, ly = P["lamp"]
    r.poly(fillet([[lx - 13, ly - 4], [lx, ly - 2], [lx + 11, ly + 5], [lx - 9, ly + 5]], 1.5), "$lamp")
    r.draw("front")
    hw = P["hw"]
    fh = spline([[-hw, B], [-hw, -52], [-hw + 5, -76], [-hw + 16, T + 4], [0, T], [hw - 16, T + 4], [hw - 5, -76],
                 [hw, -52], [hw, B]], per=6, closed=False)
    r.poly(fh, "$body")
    r.rrect(-hw + 7, B - 5, 2 * hw - 14, 9 - B - 5, 2, "$bogie")
    r.poly(strip(fh, T - 2, T + 7), "$roof")
    r.poly(strip(fh, P["stripe"][0], B + 2), "$stripe")
    r.poly(strip(fh, B - 9, B + 2), "$stripe.shade", stroke="none")
    r.poly(fillet([[-20, a - 1], [20, a - 1], [30, b + 1], [-30, b + 1]], 4), "$window")
    r.poly([[-17, a + 3], [-6, a + 3], [-13, b - 3], [-23, b - 3]], "#ffffff", stroke="none", opacity=0.6)
    r.poly(fillet([[-13, P["stripe"][0]], [13, P["stripe"][0]], [9, -34], [-9, -34]], [0, 0, 7, 7]), "$body")
    for s in (-1, 1):
        x = s * (hw - 13)
        r.poly(fillet([[x - 9 * s, ly + 6], [x - 7 * s, ly + 1], [x + 9 * s, ly - 5], [x + 9 * s, ly + 2]], 1.5),
               "$lamp")
    r.draw()
    part(r, J, "coupler").rrect(X0 - 8, T + 14, 20, B - T - 22, 2, "$bogie")
    r.draw("front").draw()
    part(r, J, "door")
    r.rrect(P["dx"], a - 4, P["dw"], B - 5 - a + 4, 2, "$door")
    r.rrect(P["dx"] + 6, a + 1, P["dw"] - 12, 23, 3, "$window")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.58, "$roof", stroke="none")
        r.capsule([wx - R * 0.4, wy], [wx + R * 0.4, wy], 2.9, fill="$bogie", stroke="none")
        r.capsule([wx, wy - R * 0.4], [wx, wy + R * 0.4], 2.9, fill="$bogie", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * P["gx"] - 5, -12, 10, 12, 2, "$tyre")
        r.draw()


COLOURS = {
    "rounded": {"body": "#f4f7fb", "stripe": "#e8443a", "roof": "#b8c4d2", "ribbon": "#4a5a70", "window": "#bfe3ff",
                "door": "#b8c4d2", "bogie": "#98a4b5", "tyre": "#75818f", "lamp": "#ffd23f", "line": "#34435c"},
    "simple": {"body": "#f1f4f8", "stripe": "#e8443a", "roof": "#b8c4d2", "ribbon": "#4f5f76", "window": "#bfe3ff",
               "door": "#b8c4d2", "bogie": "#8b97a8", "tyre": "#697482", "lamp": "#ffd23f", "line": "#465264"},
    "professional": {"body": "#eceff3", "stripe": "#c94a3f", "roof": "#c4cad1", "ribbon": "#46566b",
                     "window": "#b9d6ee", "door": "#c4cad1", "bogie": "#7d8794", "tyre": "#626a76", "lamp": "#f3d98a",
                     "line": "#34435a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_R = {"rounded": 15, "simple": 14, "professional": 12}
LOOK = {"rounded": "a soft white toy hull with a long round nose, pill windows and fat wheels",
        "simple": "a crisp white card body with a faceted wedge nose, square windows and one straight shade cut",
        "professional": "a white car at real ratios with a long smooth nose, colour edges, a skirt shade and a gloss "
                        "streak on the windscreen"}


def build(style: str) -> Rig:
    """One style: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("High-speed train", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    swap = {"swap": "front"}
    r.view("side", {})
    r.view("front", {"body": swap, "door": swap, "coupler": swap,
                     **{f"wheel_{k}": {"swap": "front", "z": 2} for k in (1, 2, 3, 4)}})
    shut = {"x": 0, "y": 0}
    for name in ("off", "on", "open"):
        r.state(name, {"door": {"x": in_px(-(P["dw"] + 3)), "y": 0} if name == "open" else shut})
        r.state(f"{name}@front", {"door": {**shut, "swap": "front"}})
    lx, ly = P["lamp"]
    side = {"glow": (P["X1"] - 2, ly + 5), "glow_2": (lx, ly + 2)}
    fx = P["hw"] - 14
    for pid, x in (("glow", -fx), ("glow_2", fx)):
        r.glow(side[pid], GLOW_R[style] * (1 if pid == "glow" else 0.8), "#fff0b0", rays=0, parent="body",
               z=-5, pid=pid)
        r.glow((x, ly + 2), 9.5, "#fff0b0", rays=0, pid=pid, view="front")
        r.data["views"]["front"][pid]["z"] = 3
        r.data["states"]["on@front"][pid]["z"] = 3
        for st in ("off@front", "open@front"):
            r.data["states"][st][pid] = {"swap": "plain", "z": 3}
    r.beam((P["X1"] - 14, ly + 5), 140, "#fff0b0", width=(6, 30), angle=4)
    r.data["description"] = (f"{style.capitalize()} high-speed train (the streamlined lead car): {LOOK[style]}; side "
                             "view facing right with a dark window ribbon, a red stripe that widens over the nose, a "
                             "silver door behind the cab, two bogies with two wheels each and gangway bellows at the "
                             "rear (part coupler: the next car joins there); front view of the nose (windscreen, two "
                             "headlights); rolls with spinning wheels (drive); states off / on (headlights glowing) "
                             "/ open (the door slid back, showing the doorway).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "high_speed_train"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"high_speed_train-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
