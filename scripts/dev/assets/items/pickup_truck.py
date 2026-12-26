#!/usr/bin/env python3
""""pickup truck" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: cab + hood + cargo bed walls, one hull) + wheel_1 (rear) / wheel_2 (front), joints on
  the axles (the drive clip rolls them) + lid (the tailgate, hinge at its bottom edge) + bed (drawing-less spot on
  the cargo bed floor: attach a load), the same in every style;
- ``PROPS``: proportions per style (length, sill / belt / roof lines, cab, wheel size, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes, side + front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (closed / open tailgate) + colour variants.

    python scripts/dev/assets/items/pickup_truck.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/pickup_truck.py --style simple --save

Drawn side, facing right (hood right, bed left); the tyres stand on y 0. Rig coords: y down, x 0 under the middle;
light from the top left. Real size about 1.9 m tall, 5.3 m long, 2.0 m wide.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, even, fillet, ribbon, shade_split, split_pieces  # noqa: E402

META = dict(id="pickup_truck", name="pickup truck", emoji="1F6FB", group="travel_places", subgroup="transport-ground",
            tags=["pickup", "truck", "vehicle", "transport", "road", "cargo"], kind="vehicle",
            template="vehicle_wheeled", drawn="side", main="body", tier=1, aliases=["pickup", "ute", "truck"])
H_CM, D_CM = 190, 200

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "lid": ("body", 1, "lid"), "bed": ("body", 2, None)}

PROPS = {
    "rounded": {"xr": -134, "xf": 136, "sill": -28, "belt": -74, "nose": -70, "cabb": -34, "roof": -124,
                "r1": 26, "ws": 60, "R": 30, "ax1": -80, "ax2": 84, "tg": 13, "W": 132},
    "simple": {"xr": -150, "xf": 150, "sill": -24, "belt": -70, "nose": -64, "cabb": -34, "roof": -116,
               "r1": 34, "ws": 66, "R": 25, "ax1": -92, "ax2": 94, "tg": 10, "W": 124},
    "professional": {"xr": -158, "xf": 156, "sill": -22, "belt": -66, "nose": -60, "cabb": -30, "roof": -110,
                     "r1": 32, "ws": 72, "R": 24, "ax1": -100, "ax2": 100, "tg": 8, "W": 118},
}


def joints(P):
    bx = (P["xr"] + P["tg"] + P["cabb"]) / 2
    return {"body": (0.0, (P["sill"] + P["belt"]) / 2), "wheel_1": (P["ax1"], -P["R"]),
            "wheel_2": (P["ax2"], -P["R"]), "lid": (P["xr"] + P["tg"] / 2, P["sill"] - 8),
            "bed": (bx, P["belt"] + 26)}


def part(r, J, pid, z=None):
    parent, z0, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z0 if z is None else z)


def arch(cx, cy, rad, step=20):
    """Wheel-arch points, front to rear over the top (the bottom line runs right to left)."""
    return [[cx + rad * math.cos(math.radians(t)), cy - rad * math.sin(math.radians(t))] for t in range(0, 181, step)]


def side_hull(P, arch_gap=4, step=20):
    """Simple / professional side silhouette: rear bumper, bed wall, cab, windscreen, hood, nose; arches cut."""
    xr, xf, sill, belt, nose, tg = P["xr"], P["xf"], P["sill"], P["belt"], P["nose"], P["tg"]
    ar = P["R"] + arch_gap
    top = [[xr - 2, sill], [xr - 2, sill - 11], [xr + tg, sill - 11], [xr + tg, belt], [P["cabb"] - 3, belt],
           [P["cabb"], belt - 4], [P["cabb"], P["roof"] + 6], [P["cabb"] + 6, P["roof"]], [P["r1"], P["roof"]],
           [P["r1"] + 6, P["roof"] + 3], [P["ws"], belt - 3], [P["ws"] + 10, belt + 1], [xf - 10, nose],
           [xf - 2, nose + 4], [xf, sill - 12], [xf + 1, sill]]
    bottom = [[P["ax2"] + ar, sill]] + arch(P["ax2"], -P["R"], ar, step) + [[P["ax2"] - ar, sill],
              [P["ax1"] + ar, sill]] + arch(P["ax1"], -P["R"], ar, step) + [[P["ax1"] - ar, sill]]
    return top + bottom


def tailgate_pts(P):
    xr, tg = P["xr"], P["tg"]
    return [[xr, P["belt"]], [xr + tg, P["belt"]], [xr + tg, P["sill"] - 11], [xr, P["sill"] - 11]]


def draw_rounded(r, J, P):
    xr, xf, sill, belt, nose, tg, R = P["xr"], P["xf"], P["sill"], P["belt"], P["nose"], P["tg"], P["R"]
    part(r, J, "body")
    hull = [[xr + tg - 2, sill], [xr + tg - 2, belt], [P["cabb"] - 2, belt], [P["cabb"], P["roof"]],
            [P["r1"], P["roof"]], [P["ws"] + 6, belt - 2], [xf, nose + 2], [xf, sill]]
    r.poly(even(fillet(hull, [6, 8, 6, 22, 20, 12, 14, 12], 6), 3), "$body", smooth=True)
    r.capsule((xr - 4, sill - 4), (xr + 24, sill - 4), 7, 7, "$metal")
    win = [[P["cabb"] + 10, belt - 8], [P["cabb"] + 10, P["roof"] + 12], [P["r1"] - 4, P["roof"] + 12],
           [P["ws"] - 6, belt - 8]]
    r.poly(even(fillet(win, [5, 10, 10, 5], 5), 2.5), "$window", smooth=True, stroke="none")
    r.poly([[0, belt - 8], [9, belt - 8], [9, P["roof"] + 10], [0, P["roof"] + 10]], "$body", stroke="none")
    r.ellipse(xf - 6, nose + 12, 5, 7, "$lamp", stroke="none")
    r.ellipse(xr + tg + 5, belt + 12, 4, 7, "$tail", stroke="none")
    r.capsule((P["cabb"] + 14, belt + 10), (P["cabb"] + 26, belt + 10), 4, 4, "$body.shade", stroke="none")
    r.capsule((xr + tg + 14, belt + 7), (P["cabb"] - 12, belt + 7), 4, 4, "$body.shade", stroke="none")
    r.poly(even(fillet([[xr + tg + 2, sill - 12], [xf - 3, sill - 12], [xf - 3, sill - 2], [xr + tg + 2, sill - 2]],
                       [3, 5, 5, 3], 5), 2.5), "$body.shade", smooth=True, stroke="none")
    r.capsule((xf - 12, sill - 6), (xf + 4, sill - 6), 7, 7, "$metal")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    fr = [[-w2, sill], [-w2, belt + 2], [-w2 + 18, belt - 4], [-w2 + 22, P["roof"]], [w2 - 22, P["roof"]],
          [w2 - 18, belt - 4], [w2, belt + 2], [w2, sill]]
    r.poly(even(fillet(fr, [8, 10, 6, 18, 18, 6, 10, 8], 6), 3), "$body", smooth=True)
    r.poly(even(fillet([[-w2 + 26, belt - 8], [-w2 + 30, P["roof"] + 10], [w2 - 30, P["roof"] + 10],
                        [w2 - 26, belt - 8]], 8, 5), 2.5), "$window", smooth=True, stroke="none")
    r.rrect(-30, belt + 6, 60, 20, 7, "$grille", stroke="none")
    r.rrect(-24, belt + 12, 48, 8, 4, "$metal", stroke="none")
    r.ellipse(-w2 + 15, belt + 14, 8, 6, "$lamp", stroke="none").ellipse(w2 - 15, belt + 14, 8, 6, "$lamp",
                                                                       stroke="none")
    r.rrect(-w2 - 2, sill - 14, W + 4, 13, 6, "$metal")
    r.rrect(-12, sill - 12, 24, 8, 2.5, "$plate", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}", z=2)
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$hub", stroke="none")
        r.capsule((wx - R * 0.34, wy), (wx + R * 0.34, wy), R * 0.14, R * 0.14, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 15)
        r.draw("front").rrect(fx - 10, -R * 0.9, 20, R * 0.9, 6, "$tyre").draw()
    part(r, J, "lid")
    r.poly(even(fillet(tailgate_pts(P), 5, 5), 2.5), "$body", smooth=True)
    r.draw("front").draw()


def draw_simple(r, J, P):
    xr, xf, sill, belt, nose, tg, R = P["xr"], P["xf"], P["sill"], P["belt"], P["nose"], P["tg"], P["R"]
    part(r, J, "body")
    hull = side_hull(P, 4, 30)
    r.poly(hull, "$body")
    _, dark = shade_split(hull, (xr - 10, sill - 8), (xf + 10, belt + 10), least=6)
    for pc in split_pieces(dark):
        r.poly(pc, "$body.shade", stroke="none")
    top = P["roof"] + 8
    r.poly([[P["cabb"] + 8, belt - 6], [P["cabb"] + 8, top], [-4, top], [-4, belt - 6]], "$window", stroke="none")
    r.poly([[4, top], [P["r1"] + 2, top], [P["ws"] - 8, belt - 6], [4, belt - 6]], "$window", stroke="none")
    r.poly([[xr + tg + 2, belt + 4], [P["cabb"] - 6, belt + 4], [P["cabb"] - 6, belt + 12], [xr + tg + 2, belt + 12]],
           "$body.shade", stroke="none")
    r.poly([[xf - 13, nose + 6], [xf - 3, nose + 8], [xf - 3, nose + 18], [xf - 13, nose + 16]], "$lamp",
           stroke="none")
    r.poly([[xr + tg + 1, belt + 15], [xr + tg + 9, belt + 15], [xr + tg + 9, belt + 29], [xr + tg + 1, belt + 29]],
           "$tail", stroke="none")
    r.poly([[xf - 16, sill - 10], [xf - 1, sill - 10], [xf - 1, sill - 1], [xf - 16, sill - 1]], "$metal",
           stroke="none")
    r.poly([[xr, sill - 9], [xr + 16, sill - 9], [xr + 16, sill - 1], [xr, sill - 1]], "$metal", stroke="none")
    r.rrect(-6, belt + 16, 14, 8, 1.2, "$body.shade", stroke="none")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    fr = [[-w2, sill], [-w2, belt + 2], [-w2 + 16, belt - 4], [-w2 + 22, P["roof"]], [w2 - 22, P["roof"]],
          [w2 - 16, belt - 4], [w2, belt + 2], [w2, sill]]
    r.poly(fillet(fr, 3, 3), "$body")
    r.poly([[-w2 + 24, belt - 6], [-w2 + 28, top], [w2 - 28, top], [w2 - 24, belt - 6]], "$window", stroke="none")
    _, dark = shade_split(fr, (-w2 - 4, sill - 10), (w2 + 4, belt + 14), least=6)
    for pc in split_pieces(dark):
        r.poly(pc, "$body.shade", stroke="none")
    r.rrect(-30, belt + 6, 60, 18, 2, "$grille", stroke="none")
    r.rrect(-25, belt + 11, 50, 8, 1, "$metal", stroke="none")
    r.rrect(-w2 + 5, belt + 8, 18, 10, 1.5, "$lamp", stroke="none")
    r.rrect(w2 - 23, belt + 8, 18, 10, 1.5, "$lamp", stroke="none")
    r.rrect(-w2 + 2, sill - 11, W - 4, 10, 1.5, "$metal", stroke="none")
    r.rrect(-11, sill - 10, 22, 7, 1, "$plate", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.54, "$hub", stroke="none")
        r.rrect(wx - R * 0.42, wy - R * 0.16, R * 0.84, R * 0.32, 1, "$hub.shade", stroke="none")
        r.rrect(wx - R * 0.16, wy - R * 0.42, R * 0.32, R * 0.84, 1, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 14)
        r.draw("front").rrect(fx - 9, -R * 0.9, 18, R * 0.9, 2, "$tyre").draw()
    part(r, J, "lid")
    r.poly(fillet(tailgate_pts(P), 1.5, 3), "$body")
    r.draw("front").draw()


def draw_professional(r, J, P):
    xr, xf, sill, belt, nose, tg, R = P["xr"], P["xf"], P["sill"], P["belt"], P["nose"], P["tg"], P["R"]
    part(r, J, "body")
    hull = side_hull(P, 3, 15)
    r.poly(fillet(hull, 2, 3), "$body")
    band = clip(hull, [[xr - 4, sill - 13], [xf + 4, sill - 13], [xf + 4, sill + 2], [xr - 4, sill + 2]])
    for pc in split_pieces(band):
        r.poly(pc, "$body.shade", stroke="none")
    top = P["roof"] + 7
    r.poly(fillet([[P["cabb"] + 6, belt - 5], [P["cabb"] + 6, top], [-2, top], [-2, belt - 5]], 2, 3), "$window")
    r.poly(fillet([[5, top], [P["r1"] + 2, top], [P["ws"] - 7, belt - 5], [5, belt - 5]], 2, 3), "$window")
    r.poly([[P["r1"] - 6, top + 2], [P["r1"] - 1, top + 2], [P["ws"] - 20, belt - 7], [P["ws"] - 25, belt - 7]],
           "#ffffff", stroke="none", opacity=0.7)
    for x in (1, P["ws"] + 2):
        r.poly([[x - 2, belt - 4], [x + 2, belt - 4], [x + 2, sill - 14], [x - 2, sill - 14]], "$body.shade",
               stroke="none")
    r.poly([[P["cabb"], belt - 2], [P["cabb"] + 4, belt - 2], [P["cabb"] + 4, sill - 14],
            [P["cabb"], sill - 14]], "$body.shade", stroke="none")
    r.rrect(-14, belt + 5, 10, 4, 1.5, "$body.shade", stroke="none")
    r.rrect(P["ws"] - 18, belt + 5, 10, 4, 1.5, "$body.shade", stroke="none")
    r.poly([[xr + tg + 3, belt + 3], [P["cabb"] - 4, belt + 3], [P["cabb"] - 4, belt + 7],
            [xr + tg + 3, belt + 7]], "$body.shade", stroke="none")
    r.poly(ribbon([[xr + tg + 10, belt + 10], [P["cabb"] - 30, belt + 9.5], [P["ws"], belt + 9],
                   [xf - 24, nose + 9]], 2.2, 1.2, tip=4), "$body.light", smooth=True, stroke="none")
    r.poly([[xf - 14, nose + 5], [xf - 4, nose + 7], [xf - 3, nose + 15], [xf - 14, nose + 13]], "$lamp")
    r.poly([[xr + tg, belt + 3], [xr + tg + 5, belt + 3], [xr + tg + 5, belt + 20], [xr + tg, belt + 20]], "$tail")
    r.rrect(xf - 20, sill - 11, 21, 11, 2, "$metal")
    r.rrect(xr - 3, sill - 10, 20, 10, 2, "$metal")
    r.poly(fillet([[P["ws"] - 12, belt - 14], [P["ws"] - 2, belt - 14], [P["ws"] - 2, belt - 5],
                   [P["ws"] - 12, belt - 5]], 2, 3), "$body.shade")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    fr = [[-w2, sill], [-w2, belt + 2], [-w2 + 14, belt - 3], [-w2 + 20, P["roof"]], [w2 - 20, P["roof"]],
          [w2 - 14, belt - 3], [w2, belt + 2], [w2, sill]]
    r.poly(fillet(fr, [2, 4, 3, 6, 6, 3, 4, 2], 3), "$body")
    r.poly(fillet([[-w2 + 22, belt - 5], [-w2 + 26, top], [w2 - 26, top], [w2 - 22, belt - 5]], 3, 3), "$window")
    r.poly([[-w2 + 32, top + 2], [-w2 + 38, top + 2], [-w2 + 31, belt - 7], [-w2 + 25, belt - 7]], "#ffffff",
           stroke="none", opacity=0.7)
    for s in (-1, 1):
        r.poly(fillet([[s * (w2 - 10), belt - 8], [s * (w2 + 2), belt - 8], [s * (w2 + 2), belt - 16],
                       [s * (w2 + 9), belt - 16], [s * (w2 + 9), belt - 3], [s * (w2 - 10), belt - 3]], 2, 3),
               "$body.shade")
    band = clip(fr, [[-w2 - 2, sill - 13], [w2 + 2, sill - 13], [w2 + 2, sill + 2], [-w2 - 2, sill + 2]])
    for pc in split_pieces(band):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(ribbon([[-w2 + 8, belt + 4], [0, belt + 3.5], [w2 - 8, belt + 4]], 1.6, 1.0, tip=4), "$body.light",
           smooth=True, stroke="none")
    r.rrect(-28, belt + 7, 56, 20, 2, "$metal")
    r.rrect(-24, belt + 10, 48, 14, 1.5, "$grille")
    r.rrect(-w2 + 4, belt + 8, 18, 10, 2, "$lamp")
    r.rrect(w2 - 22, belt + 8, 18, 10, 2, "$lamp")
    r.rrect(-w2 + 1, sill - 11, W - 2, 11, 2, "$metal")
    r.rrect(-11, sill - 10, 22, 7, 1, "$plate")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.6, "$hub")
        r.circle(wx, wy, R * 0.22, "$hub.shade", stroke="none")
        for i in range(5):
            a = math.radians(90 + 72 * i)
            r.circle(wx + R * 0.4 * math.cos(a), wy - R * 0.4 * math.sin(a), R * 0.1, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w2 - 13)
        r.draw("front").rrect(fx - 9, -R * 0.85, 18, R * 0.85, 2, "$tyre").draw()
    part(r, J, "lid")
    r.poly(fillet(tailgate_pts(P), 1.5, 3), "$body")
    r.poly([[P["xr"] + 1, belt + 3], [P["xr"] + tg - 1, belt + 3], [P["xr"] + tg - 1, belt + 7],
            [P["xr"] + 1, belt + 7]], "$body.shade", stroke="none")
    r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#3d8bff", "window": "#bfe3ff", "tyre": "#555a63", "hub": "#d7dde4", "metal": "#b8c4d2",
                "lamp": "#ffd23f", "tail": "#e8443a", "grille": "#4a4f5a", "plate": "#fff3dc", "line": "#143468"},
    "simple": {"body": "#3d8bff", "window": "#bfe3ff", "tyre": "#575d68", "hub": "#b8c4d2", "metal": "#b8c4d2",
               "lamp": "#ffd23f", "tail": "#e8443a", "grille": "#575d68", "plate": "#fff3dc", "line": "#25549a"},
    "professional": {"body": "#3a7cc4", "window": "#b9d6ee", "tyre": "#555a63", "hub": "#c4cad1",
                     "metal": "#c4cad1", "lamp": "#e2b843", "tail": "#c94a3f", "grille": "#555a63",
                     "plate": "#f8efdc", "line": "#173250"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3a"),
              "professional": ("#4e9a58", "#1f3d23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky toy pickup: one soft hull with a tall round cab, big round wheels with hub discs",
        "simple": "cut-card pickup: straight-sided cab and bed blocks, arches cut round the wheels, one chord shade",
        "professional": "real-ratio crew-cab pickup: long bed, framed windows, door creases, mirror, five-lug wheels, "
                        "gloss streak along the shoulder"}
OPEN = -90


def _rig(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Pickup truck", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "bed")
    z_front = {"wheel_1": -1, "wheel_2": -1, "lid": -2}
    r.view("front", {p: {"swap": "front", **({"z": z_front[p]} if p in z_front else {})}
                     for p in ("body", "wheel_1", "wheel_2", "lid")})
    r.ground()
    return r


def _size(style="simple"):
    """size_cm from the simple drawing's box (the middle style): h = H_CM, w as drawn, d the front width."""
    x0, y0, x1, y1 = bounds(_rig(style).shapes())
    return {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0)), "d": D_CM}


def build(style: str) -> Rig:
    r = _rig(style)
    r.asset(size_cm=_size())
    r.state("closed", {"lid": {"rotate": 0}})
    r.state("open", {"lid": {"rotate": OPEN}})
    r.state("closed@front", {"lid": {"rotate": 0, "swap": "front"}})
    r.state("open@front", {"lid": {"rotate": 0, "swap": "front"}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} pickup truck, side view facing right (hood right, cargo bed "
                             f"left): {LOOK[style]}; blue body, colour variants {', '.join(VARIANTS)}; front view "
                             "(grille, headlamps, bumper, plate). Drives with rolling wheels (wheel_1 rear, wheel_2 "
                             "front, joints on the axles). States closed / open (part lid = the tailgate, hinged at "
                             "its foot, swings down flat). Part bed = the cargo bed floor spot a load attaches to.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "pickup_truck"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"pickup_truck-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
