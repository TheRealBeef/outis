#!/usr/bin/env python3
"""bullet train (the leading car) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: car body, window band, windows, windscreen, skirt, bogies) + wheel_1 .. wheel_4 (two
  bogies, rear to front, each joint at its axle so the wheels spin in the drive clip) + door (slides back over the
  side in state open; the doorway is drawn on the body);
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states off / on (headlights) / open +
  colour variants of the livery (blue, green, red).

    python scripts/dev/assets/items/bullet_train.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bullet_train.py --style simple --save

Drawn side, facing right: a white car whose roof falls in one long curve to a bullet nose, a coloured band round the
window row that sweeps down to the nose, a coloured skirt. Rig coords: y down, rail top at y 0, light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, shade_split, soft, spline  # noqa: E402

META = dict(id="bullet_train", name="bullet train", emoji="1F685", group="travel_places",
            subgroup="transport-ground", kind="vehicle", template="vehicle_wheeled", tier=2,
            size_cm={"h": 390, "w": 1600, "d": 330}, drawn="side", main="body",
            tags=["bullet train", "train", "railway", "rail", "express", "fast", "transport", "vehicle"],
            aliases=["shinkansen"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", 2, "wheel_1"), "wheel_2": ("body", 2, "wheel_2"),
            "wheel_3": ("body", 2, "wheel_3"), "wheel_4": ("body", 2, "wheel_4"), "door": ("body", 1, "door")}

# rig px: X0 = rear wall, X1 = nose tip, T = roof, B = skirt bottom, Nx = where the roof starts to fall, Ny = nose
# tip height, R = wheel radius, bc = bogie centres (rear, front), ws = half wheel spacing, band / win / skirt = top /
# bottom, dx / dw = door left x / width, hw = front half width, gx = front-view wheel |x|, n = side windows
PROPS = {
    "rounded": {"X0": -226, "X1": 226, "T": -122, "B": -24, "Nx": 78, "Ny": -50, "R": 16, "bc": (-142, 104),
                "ws": 23, "band": (-98, -62), "win": (-91, -69), "skirt": -38, "dx": 44, "dw": 34, "hw": 49,
                "gx": 25, "n": 5},
    "simple": {"X0": -228, "X1": 230, "T": -120, "B": -20, "Nx": 80, "Ny": -48, "R": 13, "bc": (-146, 110),
               "ws": 22, "band": (-97, -62), "win": (-91, -69), "skirt": -34, "dx": 44, "dw": 30, "hw": 48,
               "gx": 25, "n": 6},
    "professional": {"X0": -238, "X1": 240, "T": -118, "B": -17, "Nx": 78, "Ny": -44, "R": 11, "bc": (-158, 116),
                     "ws": 21, "band": (-96, -64), "win": (-90, -71), "skirt": -30, "dx": 46, "dw": 27, "hw": 48,
                     "gx": 24, "n": 8},
}


def joints(P):
    (rear, front), ws, R = P["bc"], P["ws"], P["R"]
    return {"body": (0.0, 0.0), "wheel_1": (rear - ws, -R), "wheel_2": (rear + ws, -R), "wheel_3": (front - ws, -R),
            "wheel_4": (front + ws, -R), "door": (P["dx"] + P["dw"] / 2, P["skirt"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def edge_x(hull, y):
    """The hull's rightmost x at height y."""
    xs = []
    for (ax, ay), (bx, by) in zip(hull, list(hull[1:]) + [hull[0]]):
        if (ay - y) * (by - y) <= 0 and ay != by:
            xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
    return max(xs)


def strip(hull, y0, y1, x0=-400, x1=400):
    return clip(hull, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])


def side_windows(P, gap):
    """Window spans (x0, x1) from the rear wall to the door."""
    a, b, n = P["X0"] + 18, P["dx"] - gap, P["n"]
    w = (b - a - gap * (n - 1)) / n
    return [(a + i * (w + gap), a + i * (w + gap) + w) for i in range(n)]


def sweep(P, tip=7):
    """Control points of the band's nose part: top edge out to the nose, bottom edge back."""
    (a, b), Nx, X1, Ny = P["band"], P["Nx"], P["X1"], P["Ny"]
    top = [[Nx + 22, a], [Nx + 64, a + 13], [Nx + 108, Ny - 17], [X1 + 6, Ny - tip]]
    low = [[X1 + 6, Ny + tip], [Nx + 100, Ny + 3], [Nx + 58, b + 4], [Nx + 16, b]]
    return top, low


def band_side(P, hull, curved):
    a, b = P["band"]
    top, low = sweep(P)
    if curved:
        top, low = spline(top, per=6, closed=False), spline(low, per=6, closed=False)
    return clip([[P["X0"] - 4, a], *top, *low, [P["X0"] - 4, b]], hull)


def screen(P, hull, inset):
    """The cab's side window under the falling roof line."""
    top, bot = P["T"] + 13, P["band"][0] + 9
    x0 = P["Nx"] + 28
    return [[x0 + 5, top], [edge_x(hull, top) - inset, top], [edge_x(hull, bot) - inset, bot], [x0 + 13, bot]]


def bogies(P):
    ws, R, B = P["ws"], P["R"], P["B"]
    return [(c - ws - R * 0.8, B - 8, 2 * (ws + R * 0.8), -B + 8 - R * 0.7) for c in P["bc"]]


def front_band(P, hull, curved):
    """The band seen head-on: down both sides and round under the windscreen."""
    (a, b), hw, Ny = P["band"], P["hw"], P["Ny"]
    top = [[-hw - 3, a + 4], [-hw * 0.72, a + 21], [-hw * 0.36, Ny - 17], [0, Ny - 14], [hw * 0.36, Ny - 17],
           [hw * 0.72, a + 21], [hw + 3, a + 4]]
    low = [[hw + 3, b + 4], [hw * 0.6, Ny + 5], [0, Ny + 10], [-hw * 0.6, Ny + 5], [-hw - 3, b + 4]]
    if curved:
        top, low = spline(top, per=5, closed=False), spline(low, per=5, closed=False)
    return clip([*top, *low], hull)


def hull_rounded(P):
    X0, X1, T, B, Nx, Ny = P["X0"], P["X1"], P["T"], P["B"], P["Nx"], P["Ny"]
    nose = spline([[Nx - 30, T], [Nx + 20, T + 3], [Nx + 78, T + 22], [X1 - 24, Ny - 22], [X1, Ny + 2],
                   [X1 - 12, B - 5], [X1 - 34, B]], per=8, closed=False)
    back = fillet([[X1 - 40, B], [X0, B], [X0, T], [Nx - 34, T]], [0, 15, 24, 0], 6)
    return even([*nose, *back], 5)


def draw_rounded(r, J, P):
    T, B, R = P["T"], P["B"], P["R"]
    hull = hull_rounded(P)
    part(r, J, "body")
    r.poly(hull, "$body", smooth=True)
    for x, y, w, h in bogies(P):
        r.rrect(x, y, w, h, 8, "$bogie")
    r.poly(band_side(P, hull, True), "$stripe", stroke="none")
    r.poly(strip(hull, P["skirt"], B + 2), "$stripe.shade", stroke="none")
    for a, b in side_windows(P, 12):
        r.rrect(a, P["win"][0], b - a, P["win"][1] - P["win"][0], 9, "$window", stroke="none")
    r.poly(soft(screen(P, hull, 10), [6, 5, 9, 7], count=30), "$glass", smooth=True, stroke="none")
    r.rrect(P["dx"], P["band"][0] - 8, P["dw"], P["skirt"] - P["band"][0] + 6, 8, "$glass", stroke="none")
    r.ellipse(P["X1"] - 24, P["Ny"] - 1, 10, 6.5, "$lamp", stroke="none")
    r.ellipse(P["X0"] + 10, -50, 6.5, 7, "$tail", stroke="none")
    r.draw("front")
    hw, gx, Ny = P["hw"], P["gx"], P["Ny"]
    fh = soft([[-hw, B], [-hw, -86], [-hw + 12, T], [hw - 12, T], [hw, -86], [hw, B]], [16, 26, 28, 28, 26, 16],
              count=64)
    r.poly(fh, "$body", smooth=True)
    r.rrect(-hw + 8, B - 8, 2 * hw - 16, -B - 2, 7, "$bogie")
    r.poly(front_band(P, fh, True), "$stripe", stroke="none")
    r.poly(strip(fh, P["skirt"], B + 2), "$stripe.shade", stroke="none")
    r.poly(soft([[-24, T + 11], [24, T + 11], [32, P["band"][0] + 11], [-32, P["band"][0] + 11]], [8, 8, 9, 9],
                count=36), "$glass", smooth=True, stroke="none")
    for s in (-1, 1):
        r.ellipse(s * 33, Ny - 9, 7.5, 6.5, "$lamp", stroke="none")
    r.rrect(-16, Ny - 8, 32, 12, 6, "$body", stroke="none")
    r.draw()
    part(r, J, "door")
    top = P["band"][0] - 8
    r.rrect(P["dx"], top, P["dw"], P["skirt"] - 2 - top, 8, "$door", stroke="none")
    r.rrect(P["dx"] + 7, P["win"][0], P["dw"] - 14, 22, 7, "$window", stroke="none")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        tri = [[wx + R * 0.62 * math.cos(math.radians(a)), wy + R * 0.62 * math.sin(math.radians(a))]
               for a in (-90, 30, 150)]
        r.poly(soft(tri, 4, count=18), "$hub", smooth=True, stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * gx - 7, -15, 14, 15, 5, "$tyre")
        r.draw()


def hull_simple(P):
    X0, X1, T, B, Nx, Ny = P["X0"], P["X1"], P["T"], P["B"], P["Nx"], P["Ny"]
    return fillet([[X0, B], [X0, T], [Nx, T], [Nx + 74, T + 20], [X1 - 18, Ny - 16], [X1, Ny + 4], [X1 - 14, B]],
                  [3, 6, 5, 5, 5, 5, 4])


def draw_simple(r, J, P):
    X0, X1, T, B, R = P["X0"], P["X1"], P["T"], P["B"], P["R"]
    hull = hull_simple(P)
    part(r, J, "body")
    r.poly(hull, "$body")
    for x, y, w, h in bogies(P):
        r.rect(x, y, w, h, "$bogie", r=3)
    cut = ([X0 + 170, B + 1], [X1 + 1, P["Ny"] - 24])
    dark = shade_split(hull, *cut, least=6)[1]
    r.poly(dark, "$body.shade", stroke="none")
    for area in (band_side(P, hull, False), strip(hull, P["skirt"], B + 2)):
        r.poly(area, "$stripe", stroke="none")
        low = shade_split(area, *cut, least=6)[1]
        if low:
            r.poly(low, "$stripe.shade", stroke="none")
    for a, b in side_windows(P, 10):
        r.rect(a, P["win"][0], b - a, P["win"][1] - P["win"][0], "$window", r=3, stroke="none")
    r.poly(screen(P, hull, 8), "$glass", stroke="none")
    r.rect(P["dx"], P["band"][0] - 7, P["dw"], P["skirt"] - P["band"][0] + 5, "$glass", r=3, stroke="none")
    x, y = X1 - 27, P["Ny"]
    r.poly([[x - 10, y - 8], [x + 5, y - 6], [x + 12, y + 5], [x - 10, y + 5]], "$lamp", stroke="none")
    r.rect(X0 + 4, -56, 13, 13, "$tail", stroke="none")
    r.draw("front")
    hw, gx, Ny = P["hw"], P["gx"], P["Ny"]
    fh = fillet([[-hw + 4, B], [-hw, -46], [-hw, -88], [-hw + 20, T], [hw - 20, T], [hw, -88], [hw, -46],
                 [hw - 4, B]], [3, 4, 5, 5, 5, 5, 4, 3])
    r.poly(fh, "$body")
    r.rect(-hw + 8, B - 6, 2 * hw - 16, -B - 2, "$bogie", r=2)
    cut = ([-hw * 0.2, B + 1], [hw + 1, -72])
    r.poly(shade_split(fh, *cut, least=6)[1], "$body.shade", stroke="none")
    r.poly(front_band(P, fh, False), "$stripe", stroke="none")
    r.poly(strip(fh, P["skirt"], B + 2), "$stripe", stroke="none")
    r.poly(fillet([[-22, T + 9], [22, T + 9], [31, P["band"][0] + 11], [-31, P["band"][0] + 11]], 3), "$glass",
           stroke="none")
    for s in (-1, 1):
        r.poly([[s * 22, Ny - 9], [s * 38, Ny - 17], [s * 38, Ny - 6], [s * 25, Ny - 1]], "$lamp", stroke="none")
    r.poly([[-12, Ny - 8], [12, Ny - 8], [17, Ny - 2], [12, Ny + 4], [-12, Ny + 4], [-17, Ny - 2]], "$body",
           stroke="none")
    r.draw()
    part(r, J, "door")
    top = P["band"][0] - 7
    r.rect(P["dx"], top, P["dw"], P["skirt"] - 2 - top, "$door", r=3, stroke="none")
    r.rect(P["dx"] + 6, P["win"][0], P["dw"] - 12, 22, "$window", r=2, stroke="none")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        r.poly([[wx, wy - R * 0.6], [wx + R * 0.52, wy + R * 0.3], [wx - R * 0.52, wy + R * 0.3]], "$hub",
               stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rect((-1 if k == 1 else 1) * gx - 6, -13, 12, 13, "$tyre", r=2)
        r.draw()


def hull_professional(P):
    X0, X1, T, B, Nx, Ny = P["X0"], P["X1"], P["T"], P["B"], P["Nx"], P["Ny"]
    nose = spline([[Nx - 20, T], [Nx + 26, T + 3], [Nx + 76, T + 18], [Nx + 124, Ny - 26], [X1 - 9, Ny - 9],
                   [X1, Ny + 6], [X1 - 8, B - 4], [X1 - 24, B]], per=7, closed=False)
    back = fillet([[X1 - 28, B], [X0, B], [X0, T], [Nx - 24, T]], [0, 2, 6, 0], 4)
    return [*nose, *back]


def draw_professional(r, J, P):
    X0, X1, T, B, R = P["X0"], P["X1"], P["T"], P["B"], P["R"]
    hull = hull_professional(P)
    part(r, J, "body")
    r.poly(hull, "$body")
    for x, y, w, h in bogies(P):
        r.rrect(x, y, w, h, 3, "$bogie")
    r.poly(strip(hull, P["skirt"] - 9, P["skirt"]), "$body.shade", stroke="none")
    r.poly(band_side(P, hull, True), "$stripe")
    r.poly(strip(hull, P["skirt"], B + 2), "$stripe")
    r.poly(strip(hull, B - 6.5, B + 2), "$stripe.shade", stroke="none")
    r.rrect(X0 + 10, T + 6, P["Nx"] - X0 - 10, 6.5, 3, "#ffffff", stroke="none")
    for a, b in side_windows(P, 9):
        r.rrect(a, P["win"][0], b - a, P["win"][1] - P["win"][0], 4, "$window")
    ws = screen(P, hull, 7)
    r.poly(fillet(ws, 3), "$glass")
    r.poly([[ws[0][0] + 7, ws[0][1] + 3], [ws[0][0] + 15, ws[0][1] + 3], [ws[3][0] + 11, ws[3][1] - 3],
            [ws[3][0] + 5, ws[3][1] - 3]], "#ffffff", stroke="none", opacity=0.6)
    r.rrect(P["dx"], P["band"][0] - 7, P["dw"], P["skirt"] - P["band"][0] + 5, 3, "$glass", stroke="none")
    x, y = X1 - 28, P["Ny"] - 1
    r.poly(fillet([[x - 9, y - 5], [x + 4, y - 4], [x + 11, y + 3], [x - 7, y + 4]], 2), "$lamp")
    r.rrect(X0 + 3, -53, 7, 11, 1.5, "$tail")
    r.draw("front")
    hw, gx, Ny = P["hw"], P["gx"], P["Ny"]
    fh = spline([[-hw + 5, B], [-hw + 1, -42], [-hw, -70], [-hw + 6, -96], [-hw * 0.56, T + 3], [0, T],
                 [hw * 0.56, T + 3], [hw - 6, -96], [hw, -70], [hw - 1, -42], [hw - 5, B]], per=6, closed=False)
    r.poly(fh, "$body")
    r.rrect(-hw + 9, B - 6, 2 * hw - 18, -B - 1, 2, "$bogie")
    r.poly(strip(fh, P["skirt"] - 9, P["skirt"]), "$body.shade", stroke="none")
    r.poly(front_band(P, fh, True), "$stripe")
    r.poly(strip(fh, P["skirt"], B + 2), "$stripe")
    r.poly(strip(fh, B - 6.5, B + 2), "$stripe.shade", stroke="none")
    gt, gb = T + 9, P["band"][0] + 11
    r.poly(fillet([[-20, gt], [20, gt], [30, gb], [-30, gb]], 4), "$glass")
    r.poly([[-16, gt + 3], [-8, gt + 3], [-16, gb - 3], [-24, gb - 3]], "#ffffff", stroke="none", opacity=0.6)
    for s in (-1, 1):
        r.poly(fillet([[s * 22, Ny - 8], [s * 37, Ny - 16], [s * 37, Ny - 7], [s * 25, Ny - 1]], 2), "$lamp")
    r.ellipse(0, Ny - 2, 17, 8.5, "$body")
    r.draw()
    part(r, J, "door")
    top = P["band"][0] - 7
    r.rrect(P["dx"], top, P["dw"], P["skirt"] - 2 - top, 3, "$door")
    r.rrect(P["dx"] + 6, P["win"][0], P["dw"] - 12, 21, 3, "$window")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.62, "$hub")
        r.rrect(wx - R * 0.55, wy - 3, R * 1.1, 6, 1.5, "$bogie", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * gx - 5, -12, 10, 12, 2, "$tyre")
        r.draw()


COLOURS = {
    "rounded": {"body": "#f4f6f9", "stripe": "#3d8bff", "window": "#bfe3ff", "glass": "#4a5f7d", "door": "#b8c4d2", "bogie": "#6b7380", "tyre": "#575d68", "hub": "#b8c4d2", "lamp": "#ffd23f",
                "tail": "#e8443a", "line": "#2f3a48"},
    "simple": {"body": "#eef1f5", "stripe": "#3d8bff", "window": "#bfe3ff", "glass": "#4a5f7d", "door": "#b8c4d2", "bogie": "#6b7380", "tyre": "#575d68", "hub": "#b8c4d2", "lamp": "#ffd23f",
               "tail": "#e8443a", "line": "#4a5563"},
    "professional": {"body": "#eceff2", "stripe": "#3a7cc4", "window": "#b9d6ee", "glass": "#4c6078",
                     "door": "#c4cad1", "bogie": "#6b7380", "tyre": "#555a63", "hub": "#c4cad1",
                     "lamp": "#e2b843", "tail": "#c94a3f", "line": "#3d4550"},
}
LIVERY = {"rounded": {"blue": "#3d8bff", "green": "#5cc46a", "red": "#e8443a"},
          "simple": {"blue": "#3d8bff", "green": "#5cc46a", "red": "#e8443a"},
          "professional": {"blue": "#3a7cc4", "green": "#4e9a58", "red": "#c94a3f"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_R = {"rounded": 16, "simple": 15, "professional": 13}
GLOW_AT = {"rounded": 8, "simple": -4, "professional": -6}  # px past the nose tip: clear of the thick outline
LOOK = {"rounded": "a soft white toy hull with a fat round nose, pill windows and chunky wheels",
        "simple": "a crisp white card body with a faceted nose, square windows and one straight shade cut",
        "professional": "a white car at real ratios with a long smooth nose, colour edges, an underside shade and "
                        "gloss streaks"}


def build(style: str) -> Rig:
    """One style of the bullet train: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bullet train", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    wheels = {f"wheel_{k}": {"swap": "front", "z": 2} for k in (1, 2, 3, 4)}
    r.view("side", {})
    r.view("front", {"body": {"swap": "front"}, "door": {"swap": "front"}, **wheels})
    for st in ("off", "on", "open"):
        r.state(st, {"door": {"x": in_px(-P["dw"] - 4) if st == "open" else 0, "y": 0}})
        r.state(f"{st}@front", {"door": {"x": 0, "y": 0, "swap": "front"}})
    r.glow((P["X1"] + GLOW_AT[style], P["Ny"]), GLOW_R[style], GLOW[style], states=("on",), rays=0, parent="body", z=-5)
    r.beam((P["X1"] - 12, P["Ny"]), 140, GLOW[style], width=(6, 30), angle=4)
    r.glow((-31, P["Ny"] - 8), 9.5, GLOW[style], rays=0, view="front")
    r.glow((31, P["Ny"] - 8), GLOW_R[style], GLOW[style], states=("on",), rays=0, parent="body", z=-5, pid="glow_2")
    r.glow((31, P["Ny"] - 8), 9.5, GLOW[style], rays=0, view="front", pid="glow_2")
    for pid in ("glow", "glow_2"):
        r.data["views"]["front"][pid]["z"] = 3
        r.data["states"]["on@front"][pid]["z"] = 3
        for st in ("off@front", "open@front"):
            r.data["states"][st][pid] = {"swap": "plain", "z": 3}
    for name, fill in LIVERY[style].items():
        r.variant("colour", name, colours={"stripe": fill})
    r.data["description"] = (f"{style.capitalize()} bullet train (the leading car): {LOOK[style]}; side view facing "
                             "right, the roof falling in one long curve to the nose, a blue band round the window row "
                             "sweeping down to the headlight, a blue skirt, a dark cab window, a silver sliding door "
                             "and two bogies with two wheels each; front view of the nose (windscreen, two "
                             "headlights, nose cap); rolls with spinning wheels (drive); states off / on (headlights "
                             "glow) / open (the door slid back, showing the doorway); colour variants blue, green, "
                             "red (the band and skirt).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "bullet_train"),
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
        sheet.save(os.path.join(a.out, f"bullet_train-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
