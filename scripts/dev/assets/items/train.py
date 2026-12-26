#!/usr/bin/env python3
"""train (a short passenger railcar) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: car body, roof unit, windows, band, bogie frames) + wheel_1 .. wheel_4 (two bogies,
  rear to front, each joint at its axle so the wheels spin in the drive clip) + door (a sliding door part over a
  dark doorway drawn on the body; state open slides it back);
- ``PROPS``: proportions per style (car length, roof, nose, windows, door, bogies, wheels, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded soft toy hull, simple faceted cut card, professional
  real-ratio contour with colour edges, shade and gloss);
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states off / on (headlights glow) /
  open (door slid back).

    python scripts/dev/assets/items/train.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/train.py --style simple --save

Drawn side, facing right: a long car with a sloped nose on the right, a windscreen in the nose, a row of side
windows, one door, a light band under the windows, a roof unit, two bogies with two wheels each. Front view: the
nose head-on (windscreen, two headlights, coupler), the underframe and the two wheel sets. Rig coords: y down,
ground (rail top) at y 0, x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, _glow_shapes, clip, fillet, shade_split, soft, spline, in_px  # noqa: E402

META = dict(id="train", name="train", emoji="1F686", group="travel_places", subgroup="transport-ground",
            tags=["train", "railway", "railcar", "rail", "passenger train", "commuter train", "transport",
                  "vehicle"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 400, "w": 1300, "d": 290}, drawn="side",
            main="body", tier=1, aliases=["railcar", "passenger train"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", 2, "wheel_1"), "wheel_2": ("body", 2, "wheel_2"),
            "wheel_3": ("body", 2, "wheel_3"), "wheel_4": ("body", 2, "wheel_4"), "door": ("body", 1, "door")}

# rig px: X0 / X1 = rear wall / nose tip x, T = roof, B = body bottom, Nx = where the nose slope starts on the
# roof, Ny = nose tip height, R = wheel radius, bc = bogie centre |x|, ws = half wheel spacing in a bogie, win
# = side window top / bottom, band = band top / bottom, dx / dw = door left x / width, hw = front-view half
# width, gx = front-view wheel |x|
PROPS = {
    "rounded": {"X0": -198, "X1": 200, "T": -128, "B": -28, "Nx": 122, "Ny": -64, "R": 17, "bc": 124, "ws": 24,
                "win": (-108, -80), "band": (-72, -60), "dx": -70, "dw": 36, "hw": 48, "gx": 26},
    "simple": {"X0": -196, "X1": 198, "T": -130, "B": -24, "Nx": 118, "Ny": -64, "R": 13, "bc": 126, "ws": 22,
               "win": (-110, -82), "band": (-74, -62), "dx": -70, "dw": 32, "hw": 47, "gx": 25},
    "professional": {"X0": -206, "X1": 208, "T": -128, "B": -22, "Nx": 120, "Ny": -56, "R": 11, "bc": 136,
                     "ws": 22, "win": (-106, -80), "band": (-72, -64), "dx": -72, "dw": 30, "hw": 46, "gx": 24},
}


def joints(P):
    bc, ws, R = P["bc"], P["ws"], P["R"]
    return {"body": (0.0, 0.0), "wheel_1": (-bc - ws, -R), "wheel_2": (-bc + ws, -R), "wheel_3": (bc - ws, -R),
            "wheel_4": (bc + ws, -R), "door": (P["dx"] + P["dw"] / 2, P["B"] - 4)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def nose_x(P, y):
    """x on the nose slope (roof start -> nose tip) at height y."""
    t = (y - P["T"]) / (P["Ny"] - P["T"])
    return P["Nx"] + (P["X1"] - P["Nx"]) * max(0.0, min(1.0, t))


def side_windows(P, gap):
    """Side window spans (x0, x1) between the rear wall and the windscreen, skipping the door."""
    x0, x1 = P["X0"] + 16, P["Nx"] - 20
    dl, dr = P["dx"] - gap, P["dx"] + P["dw"] + gap
    out = []
    for a, b in ((x0, dl), (dr, x1)):
        n = max(1, round((b - a) / 46))
        w = (b - a - gap * (n - 1)) / n
        out += [(round(a + i * (w + gap), 1), round(a + i * (w + gap) + w, 1)) for i in range(n)]
    return out


def windscreen(P, inset):
    top, bot = P["win"][0] - 4, P["win"][1]
    return [[P["Nx"] - 14, top], [nose_x(P, top) - inset, top], [nose_x(P, bot) - inset * 0.6, bot],
            [P["Nx"] - 14, bot]]


def band_rect(P, x0, x1):
    a, b = P["band"]
    return [[x0, a], [x1, a], [x1, b], [x0, b]]


def bogie_rects(P):
    """Bogie frame boxes (x, y, w, h) between each wheel pair, under the body."""
    bc, ws, R, B = P["bc"], P["ws"], P["R"], P["B"]
    return [(s * bc - ws - R * 0.9, B - 8, 2 * (ws + R * 0.9), B * -1 - R * 0.6 + 8) for s in (-1, 1)]


def hull_rounded(P):
    X0, X1, T, B, Nx, Ny = P["X0"], P["X1"], P["T"], P["B"], P["Nx"], P["Ny"]
    return soft([[X0, B], [X0, T], [Nx, T], [X1, Ny], [X1, B]], [16, 22, 46, 26, 14], count=90)


def draw_rounded(r, J, P):
    X0, X1, T, B, R = P["X0"], P["X1"], P["T"], P["B"], P["R"]
    hull = hull_rounded(P)
    part(r, J, "body")
    r.poly(hull, "$body", smooth=True)
    r.rrect(-74, T - 9, 84, 16, 8, "$roof")
    for x, y, w, h in bogie_rects(P):
        r.rrect(x, y, w, h, 9, "$bogie")
    for pc in (clip(hull, [[X0 - 2, T - 2], [X1 + 2, T - 2], [X1 + 2, T + 12], [X0 - 2, T + 12]]),):
        if pc:
            r.poly(pc, "$roof", stroke="none")
    r.poly(clip(hull, [[X0 - 2, B - 12], [X1 + 2, B - 12], [X1 + 2, B + 2], [X0 - 2, B + 2]]), "$body.shade",
           stroke="none")
    r.poly(clip(hull, band_rect(P, X0 - 2, X1 + 2)), "$band", stroke="none")
    for a, b in side_windows(P, 12):
        r.rrect(a, P["win"][0], b - a, P["win"][1] - P["win"][0], 9, "$window", stroke="none")
    r.poly(soft(windscreen(P, 9), [6, 6, 10, 6], count=30), "$window", smooth=True, stroke="none")
    r.rrect(P["dx"], P["win"][0] - 4, P["dw"], B - 6 - P["win"][0] + 4, 7, "$tyre", stroke="none")
    r.ellipse(X1 - 10, -44, 6, 7, "$lamp", stroke="none")
    r.ellipse(X0 + 9, -44, 5, 7, "$tail", stroke="none")
    r.draw("front")
    hw, gx = P["hw"], P["gx"]
    fh = soft([[-hw, B], [-hw, T + 10], [-hw + 10, T], [hw - 10, T], [hw, T + 10], [hw, B]], [12, 16, 20, 20, 16, 12],
              count=60)
    r.poly(fh, "$body", smooth=True)
    r.rrect(-hw + 6, B - 6, 2 * hw - 12, -B - 4, 7, "$bogie")
    r.poly(clip(fh, [[-hw - 2, T - 2], [hw + 2, T - 2], [hw + 2, T + 10], [-hw - 2, T + 10]]), "$roof",
           stroke="none")
    r.poly(clip(fh, [[-hw - 2, B - 12], [hw + 2, B - 12], [hw + 2, B + 2], [-hw - 2, B + 2]]), "$body.shade",
           stroke="none")
    r.rrect(-hw + 10, P["win"][0] - 4, 2 * hw - 20, P["win"][1] - P["win"][0] + 6, 12, "$window", stroke="none")
    r.poly(clip(fh, band_rect(P, -hw - 2, hw + 2)), "$band", stroke="none")
    for s in (-1, 1):
        r.circle(s * (hw - 17), -44, 7, "$lamp", stroke="none")
    r.rrect(-9, -46, 18, 12, 5, "$bogie", stroke="none")
    r.draw()
    part(r, J, "door")
    top = P["win"][0] - 4
    r.rrect(P["dx"], top, P["dw"], B - 6 - top, 7, "$door")
    r.rrect(P["dx"] + 7, top + 6, P["dw"] - 14, 24, 6, "$window", stroke="none")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        tri = [[wx + R * 0.62 * math.cos(math.radians(a)), wy + R * 0.62 * math.sin(math.radians(a))]
               for a in (-90, 30, 150)]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        r.poly(soft(tri, 4, count=18), "$roof", smooth=True, stroke="none")
        x = (-1 if k <= 2 else 1) * gx
        r.draw("front")
        if k in (1, 4):
            r.rrect(x - 7, -16, 14, 16, 5, "$tyre")
        r.draw()


def hull_simple(P):
    X0, X1, T, B, Nx, Ny = P["X0"], P["X1"], P["T"], P["B"], P["Nx"], P["Ny"]
    mid = (Nx + X1) / 2
    return fillet([[X0, B], [X0, T], [Nx, T], [mid + 6, (T + Ny) / 2 - 6], [X1, Ny], [X1, B]], [3, 6, 6, 6, 8, 3])


def draw_simple(r, J, P):
    X0, X1, T, B, R = P["X0"], P["X1"], P["T"], P["B"], P["R"]
    L = X1 - X0
    hull = hull_simple(P)
    part(r, J, "body")
    r.poly(hull, "$body")
    r.rect(-80, T - 10, 90, 14, "$roof", r=2)
    for x, y, w, h in bogie_rects(P):
        r.rect(x, y, w, h, "$bogie", r=3)
    r.poly(clip(hull, [[X0 - 2, T - 2], [X1 + 2, T - 2], [X1 + 2, T + 10], [X0 - 2, T + 10]]), "$roof",
           stroke="none")
    dark = shade_split(hull, [X0 + L * 0.42, B + 1], [X1 + 1, B - (B - T) * 0.62], least=6)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly(clip(hull, band_rect(P, X0 - 2, X1 + 2)), "$band", stroke="none")
    for a, b in side_windows(P, 10):
        r.rect(a, P["win"][0], b - a, P["win"][1] - P["win"][0], "$window", r=3, stroke="none")
    r.poly(windscreen(P, 8), "$window", stroke="none")
    r.rect(P["dx"], P["win"][0] - 4, P["dw"], B - 4 - P["win"][0], "$tyre", r=2, stroke="none")
    r.poly([[X1 - 14, -50], [X1 - 3, -50], [X1 - 3, -40], [X1 - 14, -40]], "$lamp", stroke="none")
    r.rect(X0 + 4, -51, 10, 12, "$tail", stroke="none")
    r.draw("front")
    hw, gx = P["hw"], P["gx"]
    fh = fillet([[-hw, B], [-hw, T + 12], [-hw + 12, T], [hw - 12, T], [hw, T + 12], [hw, B]], [3, 5, 5, 5, 5, 3])
    r.poly(fh, "$body")
    r.rect(-hw + 6, B - 6, 2 * hw - 12, -B - 4, "$bogie", r=2)
    r.poly(clip(fh, [[-hw - 2, T - 2], [hw + 2, T - 2], [hw + 2, T + 10], [-hw - 2, T + 10]]), "$roof",
           stroke="none")
    dark = shade_split(fh, [-hw * 0.1, B + 1], [hw + 1, B - (B - T) * 0.55], least=6)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.rect(-hw + 9, P["win"][0] - 4, 2 * hw - 18, P["win"][1] - P["win"][0] + 6, "$window", r=4, stroke="none")
    r.poly(clip(fh, band_rect(P, -hw - 2, hw + 2)), "$band", stroke="none")
    for s in (-1, 1):
        x = s * (hw - 16)
        r.rect(x - 7, -50, 14, 10, "$lamp", r=2, stroke="none")
    r.rect(-8, -44, 16, 10, "$bogie", r=2, stroke="none")
    r.draw()
    part(r, J, "door")
    top = P["win"][0] - 4
    r.rect(P["dx"], top, P["dw"], B - 4 - top, "$door", r=3)
    r.rect(P["dx"] + 6, top + 6, P["dw"] - 12, 22, "$window", r=2, stroke="none")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        r.poly([[wx, wy - R * 0.6], [wx + R * 0.52, wy + R * 0.3], [wx - R * 0.52, wy + R * 0.3]], "$roof",
               stroke="none")
        x = (-1 if k <= 2 else 1) * gx
        r.draw("front")
        if k in (1, 4):
            r.rect(x - 6, -14, 12, 14, "$tyre", r=2)
        r.draw()


def hull_professional(P):
    X0, X1, T, B, Nx, Ny = P["X0"], P["X1"], P["T"], P["B"], P["Nx"], P["Ny"]
    nose = spline([[Nx - 30, T], [Nx + 18, T + 4], [X1 - 22, (T + Ny) / 2 + 4], [X1 - 3, Ny + 4], [X1, B - 16],
                   [X1 - 4, B]], per=6, closed=False)
    return fillet([[X0, B], [X0, T + 4], [X0 + 6, T]], [2, 4, 0], n=3) + [list(p) for p in nose[:-1]] + \
        [[X1 - 6, B]]


def draw_professional(r, J, P):
    X0, X1, T, B, R = P["X0"], P["X1"], P["T"], P["B"], P["R"]
    hull = hull_professional(P)
    part(r, J, "body")
    r.poly(hull, "$body")
    r.rrect(-84, T - 9, 96, 11, 3, "$roof")
    for x, y, w, h in bogie_rects(P):
        r.rrect(x, y, w, h, 3, "$bogie")
        r.rect(x + 4, y + h - 7, w - 8, 5, "$bogie.shade", stroke="none")
    r.poly(clip(hull, [[X0 - 2, T - 2], [X1 + 2, T - 2], [X1 + 2, T + 8], [X0 - 2, T + 8]]), "$roof")
    r.poly(clip(hull, [[X0 - 2, B - 10], [X1 + 2, B - 10], [X1 + 2, B + 2], [X0 - 2, B + 2]]), "$body.shade",
           stroke="none")
    r.poly(clip(hull, [[X0 + 6, T + 10], [P["Nx"] - 40, T + 10], [P["Nx"] - 40, T + 15], [X0 + 6, T + 15]]),
           "$body.light", stroke="none")
    r.poly(clip(hull, band_rect(P, X0 - 2, X1 + 2)), "$band")
    for a, b in side_windows(P, 8):
        r.rrect(a, P["win"][0], b - a, P["win"][1] - P["win"][0], 3, "$window")
    ws = windscreen(P, 7)
    r.poly(ws, "$window")
    r.poly([[ws[0][0] + 6, ws[0][1] + 4], [ws[0][0] + 22, ws[0][1] + 4], [ws[0][0] + 12, ws[3][1] - 4],
            [ws[0][0] + 6, ws[3][1] - 4]], "#ffffff", stroke="none", opacity=0.6)
    r.rrect(P["dx"], P["win"][0] - 4, P["dw"], B - 4 - P["win"][0], 2, "$tyre", stroke="none")
    r.poly([[X1 - 15, -42], [X1 - 5, -44], [X1 - 3, -35], [X1 - 15, -35]], "$lamp")
    r.rrect(X0 + 2, -45, 6, 10, 1.5, "$tail")
    r.draw("front")
    hw, gx = P["hw"], P["gx"]
    fh = spline([[-hw, B], [-hw + 1, -60], [-hw + 6, T + 14], [-hw * 0.55, T + 1], [0, T], [hw * 0.55, T + 1],
                 [hw - 6, T + 14], [hw - 1, -60], [hw, B]], per=5, closed=False)
    r.poly(fh, "$body")
    r.rrect(-hw + 6, B - 6, 2 * hw - 12, -B - 4, 2, "$bogie")
    r.poly(clip(fh, [[-hw - 2, T - 2], [hw + 2, T - 2], [hw + 2, T + 8], [-hw - 2, T + 8]]), "$roof")
    r.poly(clip(fh, [[hw * 0.35, B - 10], [hw + 2, B - 10], [hw + 2, B + 2], [hw * 0.35, B + 2]]), "$body.shade",
           stroke="none")
    r.poly(clip(fh, [[-hw - 2, B - 10], [hw * 0.35, B - 10], [hw * 0.35, B + 2], [-hw - 2, B + 2]]), "$body.shade",
           stroke="none")
    r.rrect(-hw + 8, P["win"][0] - 4, 2 * hw - 16, P["win"][1] - P["win"][0] + 6, 5, "$window")
    r.poly([[-hw + 13, P["win"][0]], [-hw + 26, P["win"][0]], [-hw + 18, P["win"][1] - 2],
            [-hw + 13, P["win"][1] - 2]], "#ffffff", stroke="none", opacity=0.6)
    r.poly(clip(fh, band_rect(P, -hw - 2, hw + 2)), "$band")
    for s in (-1, 1):
        r.rrect(s * (hw - 15) - 7, -46, 14, 9, 3, "$lamp")
    r.rrect(-7, -40, 14, 9, 2, "$bogie")
    r.draw()
    part(r, J, "door")
    top = P["win"][0] - 4
    r.rrect(P["dx"], top, P["dw"], B - 4 - top, 2, "$door")
    r.rrect(P["dx"] + 5, top + 5, P["dw"] - 10, 24, 2, "$window")
    r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$roof")
        for a in (45, 135):
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            r.capsule([wx - c * R * 0.42, wy - s * R * 0.42], [wx + c * R * 0.42, wy + s * R * 0.42], 2.6,
                      fill="$bogie", stroke="none")
        x = (-1 if k <= 2 else 1) * gx
        r.draw("front")
        if k in (1, 4):
            r.rrect(x - 5, -13, 10, 13, 2, "$tyre")
        r.draw()


COLOURS = {
    "rounded": {"body": "#3d8bff", "band": "#fff3dc", "roof": "#b8c4d2", "window": "#bfe3ff", "door": "#ffd23f",
                "bogie": "#6b7380", "tyre": "#575d68", "lamp": "#ffd23f",
                "tail": "#e8443a", "line": "#143468"},
    "simple": {"body": "#3d8bff", "band": "#fff3dc", "roof": "#b8c4d2", "window": "#bfe3ff", "door": "#ffd23f",
               "bogie": "#6b7380", "tyre": "#575d68", "lamp": "#ffd23f",
               "tail": "#e8443a", "line": "#255399"},
    "professional": {"body": "#3a7cc4", "band": "#f8efdc", "roof": "#c4cad1", "window": "#b9d6ee",
                     "door": "#e2b843", "bogie": "#6b7380", "tyre": "#555a63",
                     "lamp": "#f8efdc", "tail": "#c94a3f", "line": "#17324e"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_R = {"rounded": 16, "simple": 15, "professional": 13}
LOOK = {"rounded": "a soft blue toy hull with a round nose, round-cornered windows and fat wheels",
        "simple": "a crisp blue card body with a faceted nose, square windows and one straight shade cut",
        "professional": "a blue car at real ratios with a curved nose, a cream band, colour edges, an underside "
                        "shade and gloss streaks"}


def build(style: str) -> Rig:
    """One style of the train: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Train", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    wheels = {f"wheel_{k}": {"swap": "front", "z": 2} for k in (1, 2, 3, 4)}
    r.view("side", {})
    r.view("front", {"body": {"swap": "front"}, "door": {"swap": "front"}, **wheels})
    slide = -(P["dw"] + 4)
    r.state("off", {"door": {"x": 0, "y": 0}})
    r.state("on", {"door": {"x": 0, "y": 0}})
    r.state("open", {"door": {"x": in_px(slide), "y": 0}})
    r.state("off@front", {"door": {"x": 0, "y": 0, "swap": "front"}})
    r.state("on@front", {"door": {"x": 0, "y": 0, "swap": "front"}})
    r.state("open@front", {"door": {"x": 0, "y": 0, "swap": "front"}})
    lamp = (P["X1"] - 2, -44)
    r.glow(lamp, GLOW_R[style], GLOW[style], states=("on",), rays=0, parent="body", z=-5)
    glow = next(p for p in r.data["parts"] if p["id"] == "glow")
    hw = P["hw"]
    fr = []
    for s in (-1, 1):
        fr += _glow_shapes(s * (hw - 16), -45, GLOW_R[style], GLOW[style], 0)
    glow["swaps"]["on@front"] = {"shapes": fr}
    glow["swaps"]["front"] = {"shapes": []}
    r.data["views"]["front"]["glow"] = {"swap": "front", "z": 3}
    r.data["states"]["on@front"]["glow"] = {"swap": "on@front", "z": 3}
    for st in ("off@front", "open@front"):
        r.data["states"][st]["glow"] = {"swap": "front", "z": 3}
    r.data["description"] = (f"{style.capitalize()} train (a short passenger railcar): {LOOK[style]}; side view "
                             "facing right with the sloped nose and windscreen at the front, a row of side windows, "
                             "a yellow sliding door, a cream band, a grey roof unit and two bogies with two wheels "
                             "each; front view of the nose (windscreen, two headlights, coupler); rolls with "
                             "spinning wheels (drive); states off / on (headlights lit and glowing) / open (the "
                             "door slid back over the side, showing the doorway).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "train"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"train-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
