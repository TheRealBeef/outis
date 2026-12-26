#!/usr/bin/env python3
"""Fire engine in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the box body and cab, one long block with the windscreen slope at the front) +
  wheel_1 (rear) / wheel_2 (front) on their axles, behind the body (arches cut in) + ladder (on the roof, pivot at
  its rear foot: raises in state ladder_up) + screen (the roof light bar: lenses dull at rest, lit in on) + glow
  (the light bar's glow, states on / ladder_up; flicker wavers it);
- ``PROPS``: proportions per style (length, height, wheel size, axles, cab start, windscreen, ladder, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (side + front view);
- ``build(style)``: skeleton + drawing + metadata + front view + states off / on / ladder_up (+ their @front forms).

    python scripts/dev/assets/items/fire_engine.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/fire_engine.py --style simple --save

Real size: about 3.1 m to the light bar, 8 m long, 2.5 m wide (a two-axle pumper with a roof ladder). Vehicle
template: drive rolls the wheels; emergency lights flicker in on. Rig coords face right, y down, ground at y 0,
x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet  # noqa: E402

META = dict(id="fire_engine", name="fire engine", emoji="1F692", group="travel_places", subgroup="transport-ground",
            tags=["fire engine", "fire truck", "fire", "emergency", "vehicle", "transport", "road", "ladder"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 310, "w": 800, "d": 250}, drawn="side",
            main="body", tier=1, aliases=["fire truck", "fire appliance", "pumper"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "ladder": ("body", 2, None), "screen": ("body", 3, "screen")}
PROPS = {
    "rounded": {"L": 268, "H": 104, "R": 27, "rw": -76, "fw": 78, "sill": 20, "cab0": 34, "ws": 26, "wsd": 46,
                "lh": 15, "lt": 52, "bx": 82, "bw": 17, "W": 104, "gap": 4},
    "simple": {"L": 296, "H": 100, "R": 24, "rw": -88, "fw": 92, "sill": 19, "cab0": 50, "ws": 22, "wsd": 42,
               "lh": 13, "lt": 72, "bx": 100, "bw": 18, "W": 92, "gap": 3},
    "professional": {"L": 322, "H": 100, "R": 22, "rw": -100, "fw": 106, "sill": 17, "cab0": 62, "ws": 20,
                     "wsd": 40, "lh": 11, "lt": 84, "bx": 113, "bw": 18, "W": 84, "gap": 3},
}
RAISE = -28


def joints(P):
    """Body centre, wheel axles, ladder rear foot, light bar base."""
    hx = P["L"] / 2
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (P["rw"], -P["R"]), "wheel_2": (P["fw"], -P["R"]),
            "ladder": (-hx + 8, -P["H"]), "screen": (P["bx"], -P["H"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    kw = {"std": std} if std else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **kw)


def arch(cx, cy, rad, step):
    """Arch points from the front (right) over the top to the rear, as the bottom line runs front -> rear."""
    return [[cx + rad * math.cos(math.radians(t)), cy - rad * math.sin(math.radians(t))]
            for t in range(0, 181, step)]


def side_outline(P, corner, step=15):
    """Side silhouette (rear bottom -> roof -> windscreen -> nose -> bottom with the arches) and one corner radius
    per point (``corner`` for the box corners, 0 along the arches)."""
    hx, H, R, sill = P["L"] / 2, P["H"], P["R"], P["sill"]
    ar = R + P["gap"]
    pts = [[-hx, -sill], [-hx, -H], [hx - P["ws"], -H], [hx, -H + P["wsd"]], [hx, -sill]]
    rad = [corner, corner, corner * 0.8, corner * 0.8, corner]
    for cx in (P["fw"], P["rw"]):
        a = arch(cx, -R, ar, step)
        pts += [[cx + ar, -sill]] + a + [[cx - ar, -sill]]
        rad += [0] * (len(a) + 2)
    return pts, rad


def bottom_bands(P, top, bot, inset=4):
    """The lower body band between the arches: three x spans [x0, x1] (rear, middle, front)."""
    hx, ar = P["L"] / 2, P["R"] + P["gap"]
    return [(-hx + inset, P["rw"] - ar - 2), (P["rw"] + ar + 2, P["fw"] - ar - 2), (P["fw"] + ar + 2, hx - inset)]


def front_view(r):
    pose = {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1}, "wheel_2": {"swap": "front", "z": -1},
            "ladder": {"swap": "front", "z": 2}, "screen": {"swap": "front", "z": 3}}
    return r.view("front", pose)


def draw_rounded(r, J, P):
    hx, H, R, sill, cab0 = P["L"] / 2, P["H"], P["R"], P["sill"], P["cab0"]
    pts, rad = side_outline(P, 14, step=12)
    part(r, J, "body").poly(even(fillet(pts, rad), 3), "$body", smooth=True)
    for x0, x1 in bottom_bands(P, 0, 0, inset=8):
        r.rrect(x0, -sill - 11, x1 - x0, 9, 4.5, "$body.shade", stroke="none")
    r.rrect(-hx + 7, -H + 36, P["L"] - 16, 8, 4, "$stripe", stroke="none")
    for x0, x1 in ((-hx + 14, -24), (-14, cab0 - 10)):
        r.rrect(x0, -H + 8, x1 - x0, 22, 7, "$body.shade", stroke="none")
    r.path(f"M {cab0 + 10} {-H + 10} L {hx - P['ws'] - 6} {-H + 10} Q {hx - P['ws']} {-H + 10} "
           f"{hx - P['ws'] + 4} {-H + 16} L {hx - 15} {-H + 30} L {cab0 + 10} {-H + 30} Z", "$window", stroke="none")
    r.rrect(cab0 - 4, -H + 8, 7, 24, 3.5, "$body.shade", stroke="none")
    r.ellipse(hx - 7, -sill - 20, 4, 6, "$lamp", stroke="none")
    r.rrect(hx - 16, -sill - 9, 13, 8, 4, "$metal", stroke="none")
    W = P["W"]
    w2 = W / 2
    r.draw("front")
    r.poly(even(fillet([[-w2, -sill + 4], [-w2, -H], [w2, -H], [w2, -sill + 4]], [8, 16, 16, 8]), 3), "$body",
           smooth=True)
    r.path(f"M {-w2 + 10} {-H + 12} Q {-w2 + 10} {-H + 8} {-w2 + 16} {-H + 8} L {w2 - 16} {-H + 8} "
           f"Q {w2 - 10} {-H + 8} {w2 - 10} {-H + 12} L {w2 - 12} {-H + 42} L {-w2 + 12} {-H + 42} Z", "$window",
           stroke="none")
    r.rrect(-w2 + 6, -H + 48, W - 12, 8, 4, "$stripe", stroke="none")
    r.rrect(-20, -H + 64, 40, 16, 6, "$tyre", stroke="none")
    r.ellipse(-w2 + 15, -H + 72, 7, 6, "$lamp", stroke="none")
    r.ellipse(w2 - 15, -H + 72, 7, 6, "$lamp", stroke="none")
    r.rrect(-w2 + 3, -sill - 10, W - 6, 10, 5, "$metal", stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.48, "$metal", stroke="none")
        r.capsule([wx - R * 0.28, wy], [wx + R * 0.28, wy], R * 0.14, R * 0.14, "$metal.shade", stroke="none")
        fx = s * (w2 - 17)
        r.draw("front").rrect(fx - 10, -sill - 4, 20, sill + 4, 6, "$tyre").draw()
    lh, x0, x1 = P["lh"], -hx + 4, P["lt"]
    part(r, J, "ladder").rrect(x0, -H - lh, x1 - x0, lh, lh / 2, "$metal")
    for x in range(int(x0 + 14), int(x1 - 8), 18):
        r.rrect(x, -H - lh + 4, 5, lh - 8, 2.5, "$metal.shade", stroke="none")
    r.draw("front").rrect(-38, -H - lh, 76, lh, lh / 2, "$metal").draw()
    r.draw("up@front").poly(even(fillet([[-34, -H - 4], [-24, -H - 70], [24, -H - 70], [34, -H - 4]], 8), 3),
                            "$metal", smooth=True)
    for y in (-H - 22, -H - 40, -H - 58):
        r.rrect(-22, y, 44, 6, 3, "$metal.shade", stroke="none")
    r.draw()
    bx, bw = P["bx"], P["bw"]
    part(r, J, "screen").rrect(bx - bw, -H - 12, 2 * bw, 13, 6.5, "$beacon.shade")
    r.draw("on").rrect(bx - bw, -H - 12, 2 * bw, 13, 6.5, "$beacon")
    r.rrect(bx - bw + 6, -H - 9, 2 * bw - 12, 5, 2.5, "$beacon.light", stroke="none")
    r.draw("front").rrect(-24, -H - 12, 48, 13, 6.5, "$beacon.shade")
    r.draw("on@front").rrect(-24, -H - 12, 48, 13, 6.5, "$beacon")
    r.rrect(-18, -H - 9, 36, 5, 2.5, "$beacon.light", stroke="none").draw()


def draw_simple(r, J, P):
    hx, H, R, sill, cab0 = P["L"] / 2, P["H"], P["R"], P["sill"], P["cab0"]
    pts, rad = side_outline(P, 4, step=20)
    part(r, J, "body").poly(fillet(pts, rad), "$body")
    for x0, x1 in bottom_bands(P, 0, 0):
        r.poly([[x0, -sill - 12], [x1, -sill - 15], [x1, -sill], [x0, -sill]], "$body.shade", stroke="none")
    r.rect(-hx + 4, -H + 40, P["L"] - 8, 8, "$stripe", stroke="none")
    n, x0, x1 = 3, -hx + 10, cab0 - 10
    w = (x1 - x0 - 2 * 8) / n
    for i in range(n):
        r.rect(x0 + i * (w + 8), -H + 9, w, 26, "$body.shade", r=2, stroke="none")
    r.poly([[cab0 + 10, -H + 10], [hx - P["ws"] - 4, -H + 10], [hx - 8, -H + 38], [cab0 + 10, -H + 38]], "$window",
           stroke="none")
    r.rect(cab0 - 4, -H + 6, 8, 30, "$body.shade", stroke="none")
    r.poly([[hx - 11, -sill - 27], [hx - 3, -sill - 27], [hx - 3, -sill - 17], [hx - 11, -sill - 17]], "$lamp",
           stroke="none")
    r.poly([[hx - 16, -sill - 8], [hx - 2, -sill - 8], [hx - 4, -sill + 1], [hx - 16, -sill + 1]], "$metal",
           stroke="none")
    r.poly([[-hx + 2, -sill - 8], [-hx + 14, -sill - 8], [-hx + 14, -sill + 1], [-hx + 4, -sill + 1]], "$metal",
           stroke="none")
    W = P["W"]
    w2 = W / 2
    front = [[-w2 + 2, -sill + 4], [-w2, -sill - 4], [-w2, -H + 4], [-w2 + 4, -H], [w2 - 4, -H], [w2, -H + 4],
             [w2, -sill - 4], [w2 - 2, -sill + 4]]
    r.draw("front").poly(front, "$body")
    r.poly([[-w2 + 1, -sill - 12], [w2 - 1, -sill - 17], [w2 - 1, -sill - 4], [w2 - 2, -sill + 3],
            [-w2 + 2, -sill + 3], [-w2 + 1, -sill - 4]], "$body.shade", stroke="none")
    r.poly([[-w2 + 8, -H + 8], [w2 - 8, -H + 8], [w2 - 10, -H + 40], [-w2 + 10, -H + 40]], "$window", stroke="none")
    r.rect(-w2 + 3, -H + 48, W - 6, 8, "$stripe", stroke="none")
    r.rect(-18, -H + 62, 36, 14, "$tyre", r=2, stroke="none")
    r.rect(-w2 + 7, -H + 64, 12, 9, "$lamp", r=1.5, stroke="none")
    r.rect(w2 - 19, -H + 64, 12, 9, "$lamp", r=1.5, stroke="none")
    r.rect(-w2 + 3, -sill - 10, W - 6, 9, "$metal", r=1.5, stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$metal", stroke="none")
        r.rect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, "$metal.shade", r=0.5, stroke="none")
        r.rect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, "$metal.shade", r=0.5, stroke="none")
        fx = s * (w2 - 15)
        r.draw("front").rect(fx - 9, -sill - 2, 18, sill + 2, "$tyre", r=2).draw()
    lh, x0, x1 = P["lh"], -hx + 4, P["lt"]
    part(r, J, "ladder").rect(x0, -H - lh, x1 - x0, lh, "$metal", r=2)
    for x in range(int(x0 + 12), int(x1 - 10), 20):
        r.rect(x, -H - lh + 2, 8, lh - 4, "$metal.shade", stroke="none")
    r.draw("front").rect(-36, -H - lh, 72, lh, "$metal", r=2).draw()
    r.draw("up@front").poly([[-32, -H - 2], [-24, -H - 66], [24, -H - 66], [32, -H - 2]], "$metal")
    for y in (-H - 20, -H - 36, -H - 52):
        r.rect(-21, y, 42, 8, "$metal.shade", stroke="none")
    r.draw()
    bx, bw = P["bx"], P["bw"]
    bar = [[bx - bw, -H + 1], [bx - bw, -H - 8], [bx - bw + 5, -H - 12], [bx + bw - 5, -H - 12], [bx + bw, -H - 8],
           [bx + bw, -H + 1]]
    part(r, J, "screen").poly(bar, "$beacon.shade")
    r.draw("on").poly(bar, "$beacon")
    r.rect(bx - bw + 6, -H - 8, 2 * bw - 12, 4, "$beacon.light", stroke="none")
    fbar = [[-24, -H + 1], [-24, -H - 8], [-19, -H - 12], [19, -H - 12], [24, -H - 8], [24, -H + 1]]
    r.draw("front").poly(fbar, "$beacon.shade")
    r.draw("on@front").poly(fbar, "$beacon")
    r.rect(-17, -H - 8, 34, 4, "$beacon.light", stroke="none").draw()


def draw_professional(r, J, P):
    hx, H, R, sill, cab0 = P["L"] / 2, P["H"], P["R"], P["sill"], P["cab0"]
    pts, rad = side_outline(P, 3, step=15)
    part(r, J, "body").poly(fillet(pts, rad), "$body")
    for x0, x1 in bottom_bands(P, 0, 0, inset=1):
        r.poly([[x0, -sill - 12], [x1, -sill - 12], [x1, -sill], [x0, -sill]], "$body.shade", stroke="none")
    r.poly([[-hx + 3, -H + 3], [hx - P["ws"] - 2, -H + 3], [hx - P["ws"] + 1, -H + 7], [-hx + 3, -H + 7]], "$body.light",
           stroke="none")
    r.rect(-hx, -H + 44, 2 * hx - 4, 6, "$stripe")
    n, x0, x1 = 3, -hx + 8, cab0 - 8
    w = (x1 - x0 - (n - 1) * 6) / n
    for i in range(n):
        lx = x0 + i * (w + 6)
        r.rect(lx, -H + 9, w, 30, "$metal", r=1.5)
        for y in (-H + 17, -H + 28):
            r.rect(lx + 3, y, w - 6, 4, "$metal.shade", stroke="none")
    r.poly([[cab0 + 8, -H + 8], [hx - P["ws"] - 3, -H + 8], [hx - 6, -H + 36], [cab0 + 8, -H + 36]], "$window")
    r.poly([[hx - P["ws"] - 14, -H + 10], [hx - P["ws"] - 8, -H + 10], [hx - P["ws"] - 20, -H + 34],
            [hx - P["ws"] - 26, -H + 34]], "#ffffff", stroke="none", opacity=0.7)
    r.rect(cab0 - 2, -H + 4, 4, 36, "$body.shade", stroke="none")
    r.rect(cab0 + 12, -H + 54, 12, 4, "$body.shade", stroke="none")
    r.poly([[hx - 8, -sill - 27], [hx - 1, -sill - 27], [hx - 1, -sill - 17], [hx - 8, -sill - 17]], "$lamp")
    r.rect(hx - 14, -sill - 8, 14, 9, "$metal", r=1.5)
    r.rect(-hx, -sill - 8, 12, 9, "$metal", r=1.5)
    W = P["W"]
    w2 = W / 2
    r.draw("front").poly(fillet([[-w2, -sill + 4], [-w2, -H], [w2, -H], [w2, -sill + 4]], [2, 4, 4, 2]), "$body")
    r.poly([[w2 - 10, -H + 1], [w2, -H + 4], [w2, -sill + 3], [w2 - 10, -sill + 3]], "$body.shade", stroke="none")
    r.poly([[-w2 + 6, -H + 7], [w2 - 6, -H + 7], [w2 - 7, -H + 38], [-w2 + 7, -H + 38]], "$window")
    r.poly([[-w2 + 14, -H + 9], [-w2 + 20, -H + 9], [-w2 + 13, -H + 36], [-w2 + 7, -H + 36]], "#ffffff",
           stroke="none", opacity=0.7)
    r.rect(-w2, -H + 48, W, 6, "$stripe")
    r.rect(-16, -H + 60, 32, 16, "$grille", r=1.5)
    r.rect(-13, -H + 66, 26, 4, "$metal.shade", stroke="none")
    r.rect(-w2 + 5, -H + 62, 11, 8, "$lamp", r=1.5)
    r.rect(w2 - 16, -H + 62, 11, 8, "$lamp", r=1.5)
    r.rect(-w2 + 1, -sill - 9, W - 2, 9, "$metal", r=1.5)
    r.rect(-9, -sill - 8, 18, 6, "$stripe", r=1)
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$metal")
        r.circle(wx, wy, R * 0.22, "$metal.shade", stroke="none")
        r.ellipse(wx - R * 0.24, wy - R * 0.28, R * 0.16, R * 0.09, "#ffffff", rotate=-35, stroke="none",
                  opacity=0.8)
        fx = s * (w2 - 12)
        r.draw("front").rect(fx - 8, -sill - 2, 16, sill + 2, "$tyre", r=2).draw()
    lh, x0, x1 = P["lh"], -hx + 4, P["lt"]
    part(r, J, "ladder").rect(x0, -H - lh, x1 - x0, lh, "$metal", r=1.5)
    for x in range(int(x0 + 10), int(x1 - 6), 16):
        r.rect(x, -H - lh + 3, 4, lh - 6, "$metal.shade", stroke="none")
    r.draw("front").rect(-30, -H - lh, 60, lh, "$metal", r=1.5)
    r.rect(-26, -H - lh + 3, 52, lh - 6, "$metal.shade", stroke="none").draw()
    r.draw("up@front").poly([[-28, -H - 1], [-21, -H - 64], [21, -H - 64], [28, -H - 1]], "$metal")
    for y in (-H - 16, -H - 30, -H - 44, -H - 58):
        r.rect(-21, y, 42, 4, "$metal.shade", stroke="none")
    r.draw()
    bx, bw = P["bx"], P["bw"]
    part(r, J, "screen").rect(bx - bw, -H - 3, 2 * bw, 4, "$metal", r=1)
    r.rect(bx - bw + 2, -H - 10, 2 * bw - 4, 7, "$beacon.shade", r=3)
    r.draw("on").rect(bx - bw, -H - 3, 2 * bw, 4, "$metal", r=1)
    r.rect(bx - bw + 2, -H - 10, 2 * bw - 4, 7, "$beacon", r=3)
    r.rect(bx - bw + 5, -H - 9, 2 * bw - 14, 4, "#ffffff", stroke="none", opacity=0.8)
    r.draw("front").rect(-24, -H - 3, 48, 4, "$metal", r=1)
    r.rect(-22, -H - 10, 44, 7, "$beacon.shade", r=3)
    r.draw("on@front").rect(-24, -H - 3, 48, 4, "$metal", r=1)
    r.rect(-22, -H - 10, 44, 7, "$beacon", r=3)
    r.rect(-19, -H - 9, 30, 4, "#ffffff", stroke="none", opacity=0.8).draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "window": "#bfe3ff", "tyre": "#555a63", "metal": "#b8c4d2", "lamp": "#ffd23f",
                "stripe": "#fff3dc", "beacon": "#3d8bff", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "window": "#bfe3ff", "tyre": "#575d68", "metal": "#b8c4d2", "lamp": "#ffd23f",
               "stripe": "#fff3dc", "beacon": "#3d8bff", "line": "#891710"},
    "professional": {"body": "#c94a3f", "window": "#b9d6ee", "tyre": "#555a63", "metal": "#c4cad1",
                     "lamp": "#e2b843", "stripe": "#f8efdc", "beacon": "#3a7cc4", "grille": "#555a63",
                     "line": "#501d19"},
}
GLOW = {"rounded": "#9cc8ff", "simple": "#9cc8ff", "professional": "#a9cbef"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy fire truck: one rounded hull, a cream stripe, a pill ladder, a dome light bar",
        "simple": "a cut-card fire truck: straight blocks, three locker panels, one straight shade band",
        "professional": "a clipart fire engine at real ratios: silver roller-shutter lockers, a cream stripe, "
                        "a roof ladder, a blue light bar, a gloss streak"}


def build(style: str) -> Rig:
    """One style of the fire engine: shared skeleton and metadata, that style's drawing, front view, states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fire engine", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    front_view(r)
    lad = {"rotate": 0, "swap": "plain"}
    r.state("off", {"screen": {"swap": "plain"}, "ladder": dict(lad)})
    r.state("on", {"screen": {"swap": "on"}, "ladder": dict(lad)})
    r.state("ladder_up", {"screen": {"swap": "on"}, "ladder": {"rotate": RAISE, "swap": "plain"}})
    r.state("off@front", {"screen": {"swap": "front"}, "ladder": {"rotate": 0, "swap": "front"}})
    r.state("on@front", {"screen": {"swap": "on@front"}, "ladder": {"rotate": 0, "swap": "front"}})
    r.state("ladder_up@front", {"screen": {"swap": "on@front"}, "ladder": {"rotate": 0, "swap": "up@front"}})
    gr = P["bw"] * 0.9
    r.glow((P["bx"], -P["H"] - 6), gr, GLOW[style], states=("on", "ladder_up"), parent="body", z=-5)
    r.glow((0, -P["H"] - 6), gr * 1.3, GLOW[style], states=("on", "ladder_up"), rays=8, view="front")
    r.data["description"] = (f"{style.capitalize()} red fire engine, side view facing right: {LOOK[style]}; front "
                             "view; drives with rolling wheels; states off / on (blue lights lit, flicker) / "
                             "ladder_up (the roof ladder raised about its rear foot, lights on).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "fire_engine"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fire_engine-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
