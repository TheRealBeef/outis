#!/usr/bin/env python3
""""sport utility vehicle" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the tall two-box hull) + wheel_1 (rear) / wheel_2 (front), joints on the axles (the
  drive clip rolls them) + lid (the tailgate, hinge at the roof's rear edge) + lamp (the headlamps) + rack (the
  roof rails: a load attached to it stands on the roof), the same in every style;
- ``PROPS``: proportions per style (length, sill / belt / bonnet / roof lines, wheels, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes, side + front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (closed / on / open) + colour variants.

    python scripts/dev/assets/items/sport_utility_vehicle.py                     # check sheets (no save)
    python scripts/dev/assets/items/sport_utility_vehicle.py --style simple --save

Drawn side, facing right; the tyres stand on y 0. Rig coords: y down, x 0 under the middle; light from the top
left. Real size about 1.8 m tall, 4.6 m long, 1.9 m wide.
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

META = dict(id="sport_utility_vehicle", name="sport utility vehicle", emoji="1F699", group="travel_places",
            subgroup="transport-ground", tags=["suv", "car", "vehicle", "transport", "road", "off-road", "family car"],
            kind="vehicle", template="vehicle_wheeled", drawn="side", main="body", tier=2,
            aliases=["suv", "4x4", "jeep", "off-roader", "blue car"])
H_CM, D_CM = 180, 192

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "lid": ("body", 1, "lid"), "lamp": ("body", 2, None), "rack": ("body", 1, None),
            "boot": ("body", 0.5, None)}

# xr / xf rear and front ends, hinge the roof's rear edge, r1 the windscreen's top, ws its foot, tg the
# tailgate's thickness, clad the top of the dark lower cladding, W the front width
PROPS = {
    "rounded": {"xr": -124, "xf": 126, "sill": -26, "belt": -76, "nose": -72, "hinge": -115, "roof": -126, "r1": 34,
                "ws": 66, "R": 31, "ax1": -72, "ax2": 74, "tg": 13, "clad": -37, "W": 128, "rail": 7, "top": 15,
                "dark": "$line"},
    "simple": {"xr": -138, "xf": 142, "sill": -25, "belt": -74, "nose": -67, "hinge": -124, "roof": -117, "r1": 34,
               "ws": 66, "R": 27, "ax1": -84, "ax2": 88, "tg": 11, "clad": -35, "W": 126, "rail": 8, "top": 2,
               "dark": "$inside"},
    "professional": {"xr": -148, "xf": 150, "sill": -24, "belt": -70, "nose": -63, "hinge": -131, "roof": -112,
                     "r1": 30, "ws": 66, "R": 26.5, "ax1": -91, "ax2": 95, "tg": 9, "clad": -33, "W": 124, "rail": 6, "top": 2,
                     "dark": "$inside"},
}


def joints(P):
    return {"body": (0.0, (P["sill"] + P["belt"]) / 2), "wheel_1": (P["ax1"], -P["R"]),
            "wheel_2": (P["ax2"], -P["R"]), "lid": (P["hinge"] + 4, P["roof"] + P["top"] + 3),
            "lamp": (P["xf"] - 9, P["nose"] + 13), "rack": ((P["hinge"] + P["r1"]) / 2, P["roof"]),
            "boot": (P["xr"] + P["tg"], P["belt"])}


def part(r, J, pid, z=None):
    parent, z0, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z0 if z is None else z)


def over(cx, cy, rad, y, step):
    """Points over a wheel, rear to front, from height ``y`` up over the top and down to ``y`` again."""
    a = math.asin(max(-1.0, min(1.0, (cy - y) / rad)))
    n = max(4, round((math.pi - 2 * a) / math.radians(step)))
    return [[cx - rad * math.cos(a + (math.pi - 2 * a) * i / n), cy - rad * math.sin(a + (math.pi - 2 * a) * i / n)]
            for i in range(n + 1)]


def foot(P, gap, step):
    """The hull's bottom line, rear to front, cut round both wheels."""
    return [p for ax in ("ax1", "ax2") for p in over(P[ax], -P["R"], P["R"] + gap, P["sill"], step)]


def side_hull(P, gap=4, step=20):
    """Simple / professional side silhouette without the tailgate's skin: upright tail, long flat roof, raked
    windscreen, high bonnet, blunt nose."""
    xr, xf, tg = P["xr"], P["xf"], P["tg"]
    top = [[xr - 2, P["sill"]], [xr - 2, P["clad"]], [xr + tg - 3, P["clad"]], [xr + tg - 3, P["belt"]],
           [P["hinge"] + 5, P["roof"] + 3], [P["hinge"] + 9, P["roof"]], [P["r1"] - 4, P["roof"]],
           [P["r1"] + 4, P["roof"] + 4], [P["ws"], P["belt"] - 2], [xf - 14, P["nose"]], [xf - 3, P["nose"] + 6],
           [xf, P["clad"] - 2], [xf, P["sill"] - 5], [xf - 5, P["sill"]]]
    return top + foot(P, gap, step)[::-1]


def cladding(P, gap, lip, step):
    """The dark lower cladding: rear bumper, wheel-arch lips, rocker and front bumper in one strip."""
    y = P["clad"]
    line = [[P["xr"] - 2, y]]
    for ax in ("ax1", "ax2"):
        line += over(P[ax], -P["R"], P["R"] + gap + lip, y, step)
    line += [[P["xf"], y], [P["xf"], P["sill"] - 5], [P["xf"] - 5, P["sill"]]]
    return line + foot(P, gap, step)[::-1] + [[P["xr"] - 2, P["sill"]]]


def gate(P):
    """The tailgate seen edge-on: from the roof's rear edge down over the back window to the bumper."""
    xr, tg, h = P["xr"], P["tg"], P["hinge"]
    y = P["roof"] + P["top"]
    k = 5 if P["top"] > 5 else 0
    return [[h + k, y], [h + k + 9, y], [xr + tg, P["belt"]], [xr + tg, P["clad"] - 1],
            [xr, P["clad"] - 1], [xr, P["belt"]]]


def windows(P, m, post):
    """Rear quarter, rear door and front door glass: one band under the roof cut by two posts."""
    top, bot = P["roof"] + m, P["belt"] - 3
    band = [[P["xr"] + P["tg"] + 9, bot], [P["hinge"] + 17, top], [P["r1"] - 3, top], [P["ws"] - 9, bot]]
    a, b = P["ax1"] + 12, 2
    big = 400
    return [clip(band, [[x0, -big], [x1, -big], [x1, big], [x0, big]])
            for x0, x1 in ((-big, a - post / 2), (a + post / 2, b - post / 2), (b + post / 2, big))]


def front_pts(P):
    w = P["W"] / 2
    return [[-w, P["sill"]], [-w, P["belt"] + 4], [-w + 7, P["belt"] - 4], [-w + 15, P["roof"]],
            [w - 15, P["roof"]], [w - 7, P["belt"] - 4], [w, P["belt"] + 4], [w, P["sill"]]]


def front_glass(P, m):
    w = P["W"] / 2
    return [[-w + 14, P["belt"] - 4], [-w + 21, P["roof"] + m], [w - 21, P["roof"] + m], [w - 14, P["belt"] - 4]]


def boot(r, J, P, round_):
    """The open tailgate's dark opening (shown in "open"): the rear edge cut back from the roof to the bumper."""
    part(r, J, "boot")
    r.draw("open")
    xr, tg, h = P["xr"], P["tg"], P["hinge"]
    y = P["roof"] + P["top"]
    pts = [[h + 2, y + 2], [h + 15, y + 2], [xr + tg + 14, P["belt"]], [xr + tg + 14, P["clad"] - 6],
           [xr + 1, P["clad"] - 6], [xr + 1, P["belt"]]]
    r.poly(fillet(pts, round_, 5), P["dark"], stroke="none")
    low = P["clad"] + (9 if P["top"] > 5 else -1)
    r.poly([[xr + 1, P["clad"] - 9], [xr + tg + 14, P["clad"] - 9], [xr + tg + 14, low], [xr + 1, low]], "$trim",
           stroke="none")
    r.draw()


def soft_poly(r, pts, rad, fill, **kw):
    return r.poly(even(fillet(pts, rad, 6), 2.5), fill, smooth=True, **kw)


def draw_rounded(r, J, P):
    xr, xf, sill, belt, roof, tg, R = (P[k] for k in ("xr", "xf", "sill", "belt", "roof", "tg", "R"))
    w = P["W"] / 2
    part(r, J, "body")
    hull = [[xr + 4, sill], [xr + 4, belt], [P["hinge"] + 10, roof], [P["r1"], roof], [P["ws"] + 6, belt - 1],
            [xf, P["nose"]], [xf, sill]]
    r.capsule((xr + 5, P["clad"] + 5), (xr + 24, P["clad"] + 5), 7, 7, "$trim")
    skin = even(fillet(hull, [10, 16, 18, 24, 14, 20, 12], 6), 3)
    r.poly(skin, "$body", smooth=True)
    for g in windows(P, 13, 10):
        soft_poly(r, g, 5, "$window", stroke="none")
    for ax in ("ax1", "ax2"):
        r.poly(over(P[ax], -R, R + 7, sill - 1, 10), "$trim", stroke="none")
    soft_poly(r, [[xr + 7, P["clad"]], [xf - 3, P["clad"]], [xf - 3, sill - 1], [xr + 7, sill - 1]], 5, "$trim",
              stroke="none")
    for x in (P["ax1"] + 24, 16):
        r.capsule((x, belt + 9), (x + 11, belt + 9), 4, 4, "$body.shade", stroke="none")
    r.draw("front")
    soft_poly(r, front_pts(P), [12, 12, 10, 22, 22, 10, 12, 12], "$body")
    soft_poly(r, front_glass(P, 12), 9, "$window", stroke="none")
    r.rrect(-27, belt + 8, 54, 17, 7, "$grille", stroke="none")
    soft_poly(r, [[-w + 2, P["clad"] - 2], [w - 2, P["clad"] - 2], [w - 2, sill - 1], [-w + 2, sill - 1]], 5,
              "$trim", stroke="none")
    r.rrect(-13, P["clad"] - 6, 26, 9, 3, "$plate", stroke="none")
    r.draw()
    part(r, J, "lid")
    soft_poly(r, gate(P), [5, 3, 9, 4, 4, 13], "$body")
    r.ellipse(xr + 6.5, belt + 13, 4.5, 8, "$tail", stroke="none")
    r.draw("open@front")
    soft_poly(r, [[-w + 20, roof - 21], [w - 20, roof - 21], [w - 20, roof + 12], [-w + 20, roof + 12]], 7, "$body")
    r.draw("front").draw()
    part(r, J, "lamp")
    for name, fill in (("", "$lamp"), ("lit", "$lit")):
        if name:
            r.draw(name)
        r.ellipse(xf - 8, P["nose"] + 15, 5.5, 7.5, fill, stroke="none")
        r.draw(f"{name or 'front'}{'@front' if name else ''}")
        for s in (-1, 1):
            r.circle(s * (w - 17), belt + 16, 9, fill, stroke="none")
    r.draw()
    part(r, J, "rack")
    r.capsule((P["hinge"] + 24, roof - 2), (P["r1"] - 14, roof - 2), P["rail"], P["rail"], "$metal")
    r.draw("front")
    r.capsule((-w + 31, roof - 2), (w - 31, roof - 2), P["rail"], P["rail"], "$metal")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}", z=2)
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$hub", stroke="none")
        r.capsule((wx - R * 0.34, wy), (wx + R * 0.34, wy), R * 0.15, R * 0.15, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w - 16)
        r.draw("front").rrect(fx - 11, -R, 22, R, 7, "$tyre").draw()


def draw_simple(r, J, P):
    xr, xf, sill, belt, roof, tg, R = (P[k] for k in ("xr", "xf", "sill", "belt", "roof", "tg", "R"))
    w = P["W"] / 2
    part(r, J, "body")
    hull = side_hull(P, 4, 30)
    r.poly(hull, "$body")
    _, dark = shade_split(hull, (xr - 10, P["clad"] - 2), (xf + 10, belt + 10), least=6)
    for pc in split_pieces(dark):
        r.poly(pc, "$body.shade", stroke="none")
    for g in windows(P, 9, 8):
        r.poly(g, "$window", stroke="none")
    r.poly(cladding(P, 4, 6, 30), "$trim", stroke="none")
    for x in (P["ax1"] + 20, 9):
        r.rect(x, belt + 6, 13, 7, "$body.shade", r=1, stroke="none")
    r.draw("front")
    fr = front_pts(P)
    r.poly(fillet(fr, 3, 3), "$body")
    _, dark = shade_split(fr, (-w - 4, P["clad"] - 2), (w + 4, belt + 12), least=6)
    for pc in split_pieces(dark):
        r.poly(pc, "$body.shade", stroke="none")
    r.poly(front_glass(P, 9), "$window", stroke="none")
    r.poly([[-28, belt + 8], [28, belt + 8], [23, belt + 26], [-23, belt + 26]], "$grille", stroke="none")
    r.poly([[-w + 1, P["clad"]], [w - 1, P["clad"]], [w - 1, sill - 1], [-w + 1, sill - 1]], "$trim", stroke="none")
    r.rect(-13, P["clad"] - 4, 26, 9, "$plate", r=1, stroke="none")
    r.draw()
    part(r, J, "lid")
    r.poly(gate(P), "$body")
    r.poly([[xr + 1, belt + 5], [xr + 9, belt + 5], [xr + 9, belt + 21], [xr + 1, belt + 21]], "$tail", stroke="none")
    r.draw("open@front").poly([[-w + 20, roof + 6], [-w + 20, roof - 19], [w - 20, roof - 19], [w - 20, roof + 6]],
                              "$body")
    r.draw("front").draw()
    part(r, J, "lamp")
    for name, fill in (("", "$lamp"), ("lit", "$lit")):
        if name:
            r.draw(name)
        r.poly([[xf - 18, P["nose"] + 7], [xf - 4, P["nose"] + 9], [xf - 3, P["nose"] + 19], [xf - 14, P["nose"] + 18]],
               fill, stroke="none")
        r.draw(f"{name or 'front'}{'@front' if name else ''}")
        for s in (-1, 1):
            r.poly([[s * (w - 4), belt + 9], [s * (w - 25), belt + 11], [s * (w - 22), belt + 22],
                    [s * (w - 4), belt + 22]], fill, stroke="none")
    r.draw()
    part(r, J, "rack")
    r.poly([[P["hinge"] + 20, roof + 1], [P["hinge"] + 25, roof - P["rail"]], [P["r1"] - 17, roof - P["rail"]],
            [P["r1"] - 9, roof + 1]], "$metal")
    r.draw("front")
    r.poly([[-w + 20, roof + 1], [-w + 24, roof - P["rail"]], [w - 24, roof - P["rail"]], [w - 20, roof + 1]], "$metal")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.56, "$hub", stroke="none")
        r.rrect(wx - R * 0.42, wy - R * 0.13, R * 0.84, R * 0.26, 1, "$hub.shade", stroke="none")
        r.rrect(wx - R * 0.13, wy - R * 0.42, R * 0.26, R * 0.84, 1, "$hub.shade", stroke="none")
        fx = (-1 if k == 1 else 1) * (w - 14)
        r.draw("front").rrect(fx - 10, -R, 20, R, 2, "$tyre").draw()


def draw_professional(r, J, P):
    xr, xf, sill, belt, roof, tg, R = (P[k] for k in ("xr", "xf", "sill", "belt", "roof", "tg", "R"))
    w = P["W"] / 2
    clad = P["clad"]
    part(r, J, "body")
    hull = side_hull(P, 3, 12)
    r.poly(fillet(hull[:14], [2, 2, 0, 0, 3, 5, 8, 6, 6, 10, 5, 4, 4, 3], 4) + hull[14:], "$body")
    for pc in split_pieces(clip(hull, [[xr - 9, clad - 10], [xf + 9, clad - 10], [xf + 9, 9], [xr - 9, 9]])):
        r.poly(pc, "$body.shade", stroke="none")
    for g in windows(P, 8, 5):
        r.poly(fillet(g, 2, 3), "$window")
    r.poly([[P["r1"] - 10, roof + 10], [P["r1"] - 4, roof + 10], [P["ws"] - 21, belt - 5], [P["ws"] - 27, belt - 5]],
           "#ffffff", stroke="none", opacity=0.7)
    for x in (2, P["ws"] - 3):
        r.poly([[x - 2, belt], [x + 2, belt], [x + 2, clad], [x - 2, clad]], "$body.shade", stroke="none")
    arc = over(P["ax1"], -R, R + 13, clad, 12)
    seam = [p for p in arc if p[0] >= P["ax1"] + 13]
    r.poly([[P["ax1"] + 10.2, belt], [P["ax1"] + 13.8, belt], [P["ax1"] + 14.8, seam[0][1]]]
           + [[x + 1.8, y - 1.5] for x, y in seam] + [[x - 1.8, y + 1.5] for x, y in seam[::-1]]
           + [[P["ax1"] + 10.2, seam[0][1] + 1]], "$body.shade", stroke="none")
    r.poly(ribbon([[xr + tg + 4, belt + 5], [P["ax1"] + 30, belt + 4], [P["ws"], belt + 4], [xf - 26, P["nose"] + 6]],
                  2.4, 1.4, tip=4), "$body.light", smooth=True, stroke="none")
    r.poly(cladding(P, 3, 5, 12), "$trim")
    for x in (P["ax1"] + 20, 9):
        r.rrect(x, belt + 10, 13, 4, 1.5, "$metal", stroke="none")
    r.rrect(xf - 17, sill - 6, 14, 5, 1.5, "$metal", stroke="none")
    r.poly(fillet([[P["ws"] - 15, belt - 13], [P["ws"] - 3, belt - 13], [P["ws"] - 2, belt - 3],
                   [P["ws"] - 15, belt - 3]], 3, 3), "$body.shade")
    r.draw("front")
    for s in (-1, 1):
        r.poly(fillet([[s * (w - 12), belt - 7], [s * (w - 1), belt - 7], [s * (w - 1), belt - 15],
                       [s * (w + 10), belt - 15], [s * (w + 10), belt - 3], [s * (w - 12), belt - 1]], 2, 3),
               "$body.shade")
    fr = front_pts(P)
    r.poly(fillet(fr, [3, 6, 4, 9, 9, 4, 6, 3], 4), "$body")
    r.poly([[-w, clad - 8], [w, clad - 8], [w, clad], [-w, clad]], "$body.shade", stroke="none")
    r.poly(fillet(front_glass(P, 8), 4, 3), "$window")
    r.poly([[-w + 33, roof + 10], [-w + 40, roof + 10], [-w + 32, belt - 6], [-w + 25, belt - 6]], "#ffffff",
           stroke="none", opacity=0.7)
    r.poly(ribbon([[-w + 10, belt + 3], [0, belt + 2], [w - 10, belt + 3]], 2, 1.2, tip=4), "$body.light",
           smooth=True, stroke="none")
    r.poly(fillet([[-29, belt + 8], [29, belt + 8], [24, belt + 27], [-24, belt + 27]], 2, 3), "$metal")
    r.poly(fillet([[-25, belt + 11], [25, belt + 11], [21, belt + 24], [-21, belt + 24]], 1.5, 3), "$grille")
    for x in (-13, -4.5, 4.5, 13):
        r.rect(x - 2, belt + 11.5, 4, 12, "$metal", stroke="none")
    r.poly(fillet([[-w, clad], [w, clad], [w, sill], [-w, sill]], [0, 0, 3, 3], 3), "$trim")
    r.poly(fillet([[-24, sill - 5], [24, sill - 5], [20, sill], [-20, sill]], 1, 3), "$metal", stroke="none")
    r.rrect(-12, clad - 7, 24, 8, 1, "$plate")
    r.draw()
    part(r, J, "lid")
    r.poly(fillet(gate(P), [3, 1, 2, 1, 2, 5], 3), "$body")
    r.poly([[xr, clad - 1], [xr + tg, clad - 1], [xr + tg, clad - 10], [xr, clad - 10]], "$body.shade", stroke="none")
    r.poly([[xr + 0.5, belt + 3], [xr + tg - 1, belt + 3], [xr + tg - 1, belt + 21], [xr + 0.5, belt + 21]], "$tail")
    r.draw("open@front").poly(fillet([[-w + 20, roof + 6], [-w + 22, roof - 16], [w - 22, roof - 16],
                                      [w - 20, roof + 6]], 3, 3), "$body")
    r.draw("front").draw()
    part(r, J, "lamp")
    for name, fill in (("", "$lamp"), ("lit", "$lit")):
        if name:
            r.draw(name)
        r.poly(fillet([[xf - 21, P["nose"] + 7], [xf - 3.5, P["nose"] + 9], [xf - 2.5, P["nose"] + 17],
                       [xf - 14, P["nose"] + 16]], 1.5, 3), fill)
        r.draw(f"{name or 'front'}{'@front' if name else ''}")
        for s in (-1, 1):
            r.poly(fillet([[s * (w - 3), belt + 8], [s * (w - 27), belt + 11], [s * (w - 24), belt + 20],
                           [s * (w - 3), belt + 20]], 2, 3), fill)
    r.draw()
    part(r, J, "rack")
    y = roof - P["rail"]
    a, b = P["hinge"] + 20, P["r1"] - 10
    r.poly(fillet([[a, roof + 1], [a + 6, y], [b - 10, y], [b, roof + 1]], [0, 2, 4, 0], 3), "$metal")
    r.draw("front")
    r.poly(fillet([[-w + 21, roof + 1], [-w + 24, y], [w - 24, y], [w - 21, roof + 1]], [0, 2, 2, 0], 3), "$metal")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.64, "$hub")
        for i in range(5):
            t0 = math.radians(90 + 72 * i)
            pts = [(0.24, -0.35), (0.54, -0.42), (0.54, 0.42), (0.24, 0.35)]
            r.poly([[wx + R * q * math.cos(t0 + d), wy - R * q * math.sin(t0 + d)] for q, d in pts], "$hub.shade",
                   stroke="none")
        fx = (-1 if k == 1 else 1) * (w - 13)
        r.draw("front").rrect(fx - 10, -R, 20, R, 2.5, "$tyre").draw()


COLOURS = {
    "rounded": {"body": "#3d8bff", "window": "#bfe3ff", "tyre": "#555a63", "hub": "#d7dde4", "metal": "#b8c4d2",
                "trim": "#7a8494", "lamp": "#fff3dc", "lit": "#ffd23f", "tail": "#e8443a", "grille": "#555a63",
                "plate": "#fff3dc", "line": "#143468"},
    "simple": {"body": "#3d8bff", "window": "#bfe3ff", "tyre": "#575d68", "hub": "#b8c4d2", "metal": "#b8c4d2",
               "trim": "#7a8494", "inside": "#39404c", "lamp": "#fff3dc", "lit": "#ffd23f", "tail": "#e8443a", "grille": "#575d68",
               "plate": "#fff3dc", "line": "#25549a"},
    "professional": {"body": "#3a7cc4", "window": "#b9d6ee", "tyre": "#555a63", "hub": "#c4cad1", "metal": "#c4cad1",
                     "trim": "#6f7782", "inside": "#39404c", "lamp": "#f8efdc", "lit": "#f2c94c", "tail": "#c94a3f", "grille": "#555a63",
                     "plate": "#f8efdc", "line": "#173250"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3a"),
              "professional": ("#4e9a58", "#1f3d23")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_R = {"rounded": 15, "simple": 12, "professional": 9}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a tall soft toy hull on big chunky wheels, round lamps",
        "simple": "tall cut-card hull with straight sides, arches cut round the wheels, one chord shade",
        "professional": "real-ratio hull with door creases, mirror, five-spoke wheels, barred grille, gloss on glass "
                        "and shoulder"}
OPEN = 98


def _rig(style: str):
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sport utility vehicle", "vehicle", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    boot(r, J, P, {"rounded": 5, "simple": 0.5, "professional": 1.5}[style])
    r.view("front", {"body": {"swap": "front"}, "lid": {"swap": "front", "z": -2}, "lamp": {"swap": "front"},
                     "rack": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": -1}})
    return r, r.ground()


def _size(style="simple"):
    """size_cm from the simple drawing's box (the middle style): h = H_CM, w as drawn, d the front width."""
    x0, y0, x1, y1 = bounds(_rig(style)[0].shapes())
    return {"h": H_CM, "w": round(H_CM * (x1 - x0) / (y1 - y0)), "d": D_CM}


def build(style: str) -> Rig:
    P = PROPS[style]
    r, (dx, dy) = _rig(style)
    r.asset(size_cm=_size())
    for name, turn, lamp in (("closed", 0, "plain"), ("on", 0, "lit"), ("open", OPEN, "plain")):
        r.state(name, {"lid": {"rotate": turn}, "lamp": {"swap": lamp},
                       "boot": {"swap": "open" if turn else "plain"}})
        r.state(f"{name}@front", {"lid": {"rotate": 0, "swap": "open@front" if turn else "front"},
                                  "lamp": {"swap": "lit@front" if lamp == "lit" else "front"},
                                  "boot": {"swap": "plain"}})
    fx, fy = P["W"] / 2 - 15, P["belt"] + 15
    for pid, s in (("glow", -1), ("glow_2", 1)):
        r.glow((P["xf"] - 7 + dx, P["nose"] + 13 + dy), GLOW_R[style], GLOW[style], states=("on",), rays=0, parent="body", z=-5,
               pid=pid)
        r.glow((s * fx + dx, fy + dy), 9, GLOW[style], states=("on",), rays=0, pid=pid, view="front")
        r.data["views"]["front"][pid]["z"] = 1
    r.beam((P["xf"] - 12 + dx, P["nose"] + 14 + dy), 118, GLOW[style], width=(6, 27), angle=4)
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        # cream lamps vanish on a white body: they take the glass tone there
        lamp = {"lamp": COLOURS[style]["window"]} if name == "white" else {}
        r.variant("colour", name, colours={"body": fill, "line": ink, **lamp})
    r.data["description"] = (
        f"{style.capitalize()} sport utility vehicle (SUV, 4x4), side view facing right: {LOOK[style]}; blue body, "
        f"grey lower cladding, roof rails, three side windows; colour variants {', '.join(VARIANTS)}; front view. "
        "Drives with rolling wheels (wheel_1 rear, wheel_2 front). States closed (rest) / on (headlamps lit and "
        "glowing) / open (part lid = the tailgate, hinged at the roof, swings up over the dark boot opening). Part rack = the roof rails: a "
        "load attached there stands on the roof.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "sport_utility_vehicle"),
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
        sheet.save(os.path.join(a.out, f"sport_utility_vehicle-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
