#!/usr/bin/env python3
""""tractor" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: cab + hood + chassis) + wheel_1 (the big rear wheel) + wheel_2 (the small front
  wheel), each joint at its axle so the wheels roll (drive clip) + fender (the rear mudguard over the big wheel)
  + stack (the exhaust pipe on the hood) + prop (exhaust puffs: a steam-preset emitter over the stack), the same
  in every style;
- ``PROPS``: proportions per style (roof, cab, hood, wheel sizes and axles, front-view width);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded soft toy hull and chunky round wheels, simple
  cut-card blocks with a straight chord shade, professional real-ratio farm tractor with lugged tyres) plus the
  front view;
- ``build(style)``: skeleton + drawing + metadata + front view + colour variants.

    python scripts/dev/assets/items/tractor.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/tractor.py --style simple --save

Vehicle template: drawn side facing right, wheels as parts that spin about their axles (drive clip, the items
row's motion), front view as swaps. Real size: a mid-size farm tractor, 2.8 m to the cab roof, 4 m long,
2.2 m wide over the rear tyres. Rig coords: y down, ground at y 0, x 0 near the body centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split  # noqa: E402

META = dict(id="tractor", name="tractor", emoji="1F69C", group="travel_places", subgroup="transport-ground",
            tags=["tractor", "farm tractor", "farm", "vehicle", "agriculture", "machine", "transport"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 280, "w": 400, "d": 220}, drawn="side",
            main="body", tier=1, aliases=["farm tractor", "agricultural tractor"])

SKELETON = {"body": (None, 0, "body"), "stack": ("body", -1, None), "wheel_1": ("body", 2, "wheel_1"),
            "wheel_2": ("body", 2, "wheel_2"), "fender": ("body", 3, None), "prop": ("body", -2, "prop")}

PROPS = {
    "rounded": {"top": -140, "x0": -82, "x1": -8, "ht": -84, "hf": -76, "hb": -36, "xf": 88, "R1": 41, "R2": 24,
                "a1": -46, "a2": 60, "sx": 38, "st": -112, "W": 112},
    "simple": {"top": -144, "x0": -86, "x1": -10, "ht": -86, "hf": -80, "hb": -36, "xf": 96, "R1": 42, "R2": 24,
               "a1": -50, "a2": 66, "sx": 44, "st": -118, "W": 114},
    "professional": {"top": -150, "x0": -88, "x1": -12, "ht": -92, "hf": -86, "hb": -40, "xf": 106, "R1": 45,
                     "R2": 26, "a1": -52, "a2": 72, "sx": 48, "st": -126, "W": 118},
}


def joints(P):
    return {"body": (0, P["hb"]), "wheel_1": (P["a1"], -P["R1"]), "wheel_2": (P["a2"], -P["R2"]),
            "fender": (P["a1"], -P["R1"]), "stack": (P["sx"], P["ht"] + 6), "prop": (P["sx"], P["st"] - 18)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arc(cx, cy, rad, a0, a1, step):
    """Points on a circle from angle a0 to a1 (degrees, 0 = right, 90 = up: y down)."""
    n = max(2, int(abs(a1 - a0) / step) + 1)
    return [[cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy - rad * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))] for i in range(n)]


def fender_pts(cx, cy, r_in, r_out, a0, a1, step):
    """A mudguard: the band between two arcs over the wheel top, rear (a1) to front (a0)."""
    return arc(cx, cy, r_out, a1, a0, step) + arc(cx, cy, r_in, a0, a1, step)


def draw_rounded(r, J, P):
    top, x0, x1, ht, hf, hb, xf = P["top"], P["x0"], P["x1"], P["ht"], P["hf"], P["hb"], P["xf"]
    part(r, J, "body")
    hull = [[x0, hb], [x0, top], [x1, top], [x1, ht], [xf, hf], [xf, hb]]
    r.poly(even(fillet(hull, [6, 18, 16, 6, 16, 12], 6), 3), "$body", smooth=True)
    r.rrect(x1 + 2, hb - 8, P["a2"] - x1 - 8, 18, 8, "$tyre")
    r.rrect(x0 - 8, top - 6, x1 - x0 + 16, 14, 7, "$cream")
    r.rrect(x0 + 9, top + 14, x1 - x0 - 18, 36, 10, "$glass", stroke="none")
    r.rrect(x1 + 4, hb - 11, xf - x1 - 8, 9, 4.5, "$body.shade", stroke="none")
    r.rrect(xf - 12, hf + 8, 9, 26, 4.5, "$dark", stroke="none")
    r.ellipse(xf - 10, hf + 7, 5, 5, "$cream", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    r.poly(even(fillet([[-36, -46], [-36, top], [36, top], [36, -46]], [8, 16, 16, 8], 6), 3), "$body",
           smooth=True)
    r.rrect(-42, top - 6, 84, 14, 7, "$cream")
    r.rrect(-28, top + 14, 56, 38, 10, "$glass", stroke="none")
    r.rrect(-19, ht - 4, 38, 58, 10, "$body")
    r.rrect(-12, ht + 6, 24, 40, 6, "$dark", stroke="none")
    r.rrect(-w2 + 22, -34, P["W"] - 44, 10, 5, "$tyre")
    r.draw()
    part(r, J, "stack")
    sx, st = P["sx"], P["st"]
    r.capsule([sx, ht + 10], [sx, st + 5], 5, fill="$metal")
    r.draw("front").capsule([12, ht - 4], [12, st + 5], 5, fill="$metal").draw()
    part(r, J, "prop")
    r.draw("front").draw()
    for bx in (sx,):
        r.circle(bx - 3, st - 18, 7, "$smoke", stroke="none").circle(bx + 9, st - 24, 8, "$smoke", stroke="none")
    r.draw()
    for k, R in ((1, P["R1"]), (2, P["R2"])):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$rim", stroke="none")
        r.circle(wx, wy, R * 0.2, "$dark", stroke="none")
        for i in range(4):
            a = math.radians(45 + 90 * i)
            r.circle(wx + R * 0.37 * math.cos(a), wy - R * 0.37 * math.sin(a), max(2.6, R * 0.07), "$rim.shade",
                     stroke="none")
        r.draw("front")
        if k == 1:
            for s in (-1, 1):
                r.rrect(s * (w2 - 11) - 11, -2 * R, 22, 2 * R, 10, "$tyre")
        else:
            for s in (-1, 1):
                r.rrect(s * 27 - 7, -2 * R, 14, 2 * R, 7, "$tyre")
        r.draw()
    part(r, J, "fender")
    ax, R1 = P["a1"], P["R1"]
    r.poly(even(fillet(fender_pts(ax, -R1, R1 - 1, R1 + 9, 8, 172, 12), 4), 3), "$body", smooth=True)
    r.draw("front")
    for s in (-1, 1):
        r.rrect(s * (w2 - 11) - 13, -2 * R1 - 8, 26, 14, 7, "$body")
        r.ellipse(s * (w2 - 11), -2 * R1 - 1, 6, 4, "$cream", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    top, x0, x1, ht, hf, hb, xf = P["top"], P["x0"], P["x1"], P["ht"], P["hf"], P["hb"], P["xf"]
    part(r, J, "body")
    hull = [[x0, hb], [x0, top], [x1, top], [x1, ht], [xf, hf], [xf, hb]]
    r.poly(fillet(hull, [3, 4, 4, 0, 4, 3], 3), "$body")
    r.poly(fillet([[x1 + 2, hb - 4], [P["a2"] - 4, hb - 4], [P["a2"] - 4, hb + 12], [x1 + 2, hb + 12]], 2, 2),
           "$tyre")
    r.poly(fillet([[x0 - 8, top - 6], [x1 + 8, top - 6], [x1 + 8, top + 6], [x0 - 8, top + 6]], 2, 2),
           "$cream")
    win = [[x0 + 8, top + 14], [x1 - 8, top + 14], [x1 - 8, top + 52], [x0 + 8, top + 52]]
    r.poly(fillet(win, 2, 2), "$glass", stroke="none")
    hood = [[x1, ht], [xf, hf], [xf, hb], [x1, hb]]
    _, dark = shade_split(hood, [x1, hb - 12], [xf, hb - 20], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly([[xf - 13, hf + 8], [xf - 3, hf + 8], [xf - 3, hb - 4], [xf - 13, hb - 4]], "$dark", stroke="none")
    r.rrect(xf - 10, hf + 1, 8, 6, 0.9, "$cream", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    cab = [[-36, -46], [-36, top], [36, top], [36, -46]]
    r.poly(fillet(cab, [3, 4, 4, 3], 3), "$body")
    r.poly(fillet([[-42, top - 6], [42, top - 6], [42, top + 6], [-42, top + 6]], 2, 2), "$cream")
    r.poly(fillet([[-28, top + 14], [28, top + 14], [28, top + 52], [-28, top + 52]], 2, 2), "$glass",
           stroke="none")
    hood_f = [[-19, ht - 2], [19, ht - 2], [19, -34], [-19, -34]]
    r.poly(fillet(hood_f, 3, 3), "$body")
    _, dark = shade_split(hood_f, [-19, -44], [19, -52], least=4)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly([[-11, ht + 6], [11, ht + 6], [11, -44], [-11, -44]], "$dark", stroke="none")
    r.poly([[-w2 + 22, -34], [w2 - 22, -34], [w2 - 22, -24], [-w2 + 22, -24]], "$tyre")
    r.draw()
    part(r, J, "stack")
    sx, st = P["sx"], P["st"]
    r.poly([[sx - 4, ht + 10], [sx - 4, st], [sx + 4, st], [sx + 4, ht + 10]], "$metal")
    r.draw("front").poly([[8, ht - 1], [8, st], [16, st], [16, ht - 1]], "$metal").draw()
    part(r, J, "prop")

    def puff(cx, cy, rad):
        return [[cx + rad * math.cos(math.radians(a)), cy + rad * math.sin(math.radians(a))]
                for a in range(0, 360, 45)]
    r.draw("front").draw()
    for bx in (sx,):
        r.poly(puff(bx - 3, st - 18, 7), "$smoke", stroke="none").poly(puff(bx + 9, st - 25, 8), "$smoke",
                                                                          stroke="none")
    r.draw()
    for k, R in ((1, P["R1"]), (2, P["R2"])):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre")
        n = 10 if k == 1 else 8
        for i in range(n):
            a = 2 * math.pi * i / n
            c, s = math.cos(a), math.sin(a)
            rr, hw = R - 4, max(R * 0.09, 2.7)
            r.poly([[wx + (rr - 5) * c - hw * s, wy + (rr - 5) * s + hw * c],
                    [wx + rr * c - hw * s, wy + rr * s + hw * c],
                    [wx + rr * c + hw * s, wy + rr * s - hw * c],
                    [wx + (rr - 5) * c + hw * s, wy + (rr - 5) * s - hw * c]], "$dark", stroke="none")
        r.circle(wx, wy, R * 0.52, "$rim", stroke="none")
        r.rrect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, 0.5, "$rim.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, 0.5, "$rim.shade", stroke="none")
        r.draw("front")
        if k == 1:
            for s in (-1, 1):
                r.rrect(s * (w2 - 11) - 11, -2 * R, 22, 2 * R, 3, "$tyre")
        else:
            for s in (-1, 1):
                r.rrect(s * 27 - 7, -2 * R, 14, 2 * R, 2.5, "$tyre")
        r.draw()
    part(r, J, "fender")
    ax, R1 = P["a1"], P["R1"]
    r.poly(fender_pts(ax, -R1, R1 - 1, R1 + 8, 6, 174, 28), "$body")
    r.draw("front")
    for s in (-1, 1):
        r.poly(fillet([[s * (w2 - 11) - 13, -2 * R1 - 8], [s * (w2 - 11) + 13, -2 * R1 - 8],
                       [s * (w2 - 11) + 13, -2 * R1 + 4], [s * (w2 - 11) - 13, -2 * R1 + 4]], 1.5, 2), "$body")
        r.rect(s * (w2 - 11) - 5, -2 * R1 - 5, 10, 6, "$cream", stroke="none")
    r.draw()


def lugs(cx, cy, R, depth, n):
    """A lugged tyre outline: n tread blocks round the rim (outer R, grooves at R - depth)."""
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        da = math.pi / n
        for t, rad in ((-0.55, R - depth), (-0.4, R), (0.4, R), (0.55, R - depth)):
            out.append([cx + rad * math.cos(a + t * da), cy + rad * math.sin(a + t * da)])
    return out


def draw_professional(r, J, P):
    top, x0, x1, ht, hf, hb, xf = P["top"], P["x0"], P["x1"], P["ht"], P["hf"], P["hb"], P["xf"]
    part(r, J, "body")
    hull = [[x0, hb], [x0, top], [x1, top], [x1, ht], [xf - 6, hf], [xf, hf + 8], [xf, hb], [x1, hb]]
    r.poly(fillet(hull, [2, 3, 3, 0, 4, 2, 2, 0], 4), "$body")
    r.poly(fillet([[x1 + 4, hb - 4], [P["a2"] + 10, hb - 4], [P["a2"] + 10, hb + 10], [x1 + 4, hb + 10]], 2, 3),
           "$tyre")
    r.rrect(x0 - 16, hb - 4, 12, 6, 1.5, "$tyre")
    r.poly(fillet([[x0 - 7, top - 4], [x1 + 7, top - 4], [x1 + 5, top + 5], [x0 - 5, top + 5]], 2, 3),
           "$cream")
    mid = (x0 + x1) / 2 + 4
    for a, b in ((x0 + 6, mid - 3), (mid + 3, x1 - 6)):
        r.poly([[a, top + 12], [b, top + 12], [b, -98], [a, -98]], "$glass")
        r.poly([[a + 5, top + 15], [a + 10, top + 15], [a + 4, top + 38], [a + 1, top + 38]], "#ffffff",
               stroke="none", opacity=0.6)
    r.poly([[x1 + 2, hb - 12], [xf - 2, hb - 12], [xf - 1, hb - 1], [x1 + 1, hb - 1]], "$body.shade",
           stroke="none")
    r.poly([[x1 + 6, ht + 3], [xf - 12, hf + 3], [xf - 14, hf + 6], [x1 + 6, ht + 6]], "$body.light",
           stroke="none")
    for i in range(3):
        vy = hf + 14 + i * 7
        r.rrect(xf - 34, vy, 22, 3, 1.2, "$dark", stroke="none")
    r.rrect(xf - 5, hf + 10, 5, hb - hf - 14, 1.5, "$dark", stroke="none")
    r.rrect(xf - 9, hf + 1, 7, 6, 1.5, "$cream")
    r.rrect(x1 + 2, -56, 8, 3, 1, "$tyre", stroke="none")
    w2 = P["W"] / 2
    r.draw("front")
    r.poly(fillet([[-36, -48], [-36, top], [36, top], [36, -48]], 3, 4), "$body")
    r.poly(fillet([[-42, top - 4], [42, top - 4], [40, top + 5], [-40, top + 5]], 2, 3), "$cream")
    r.poly([[-29, top + 12], [29, top + 12], [29, -98], [-29, -98]], "$glass")
    r.poly([[-22, top + 15], [-16, top + 15], [-25, top + 40], [-27, top + 40]], "#ffffff", stroke="none",
           opacity=0.6)
    r.poly(fillet([[-18, ht - 2], [18, ht - 2], [19, -36], [-19, -36]], 3, 4), "$body")
    r.poly([[-18, -48], [18, -48], [19, -37], [-19, -37]], "$body.shade", stroke="none")
    r.rrect(-11, ht + 6, 22, 42, 2, "$dark", stroke="none")
    for i in range(5):
        r.rrect(-9, ht + 11 + i * 8, 18, 3, 1, "$tyre", stroke="none")
    r.rrect(-w2 + 22, -34, P["W"] - 44, 9, 2, "$tyre")
    r.draw()
    part(r, J, "stack")
    sx, st = P["sx"], P["st"]
    r.poly([[sx - 4, ht + 12], [sx - 4, st + 2], [sx - 1, st - 2], [sx + 4, st - 2], [sx + 4, ht + 12]],
           "$metal")
    r.poly([[sx + 0.5, ht + 8], [sx + 4, ht + 8], [sx + 4, st], [sx + 0.5, st]], "$metal.shade", stroke="none")
    r.draw("front").poly([[9, ht - 1], [9, st], [16, st - 2], [16, ht - 1]], "$metal").draw()
    part(r, J, "prop")
    r.draw("front").draw()
    for bx in (sx,):
        r.circle(bx - 2, st - 16, 6, "$smoke", stroke="none").circle(bx + 8, st - 22, 7, "$smoke", stroke="none")
    r.draw()
    for k, R in ((1, P["R1"]), (2, P["R2"])):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.poly(lugs(wx, wy, R, 3.5 if k == 1 else 2.5, 18 if k == 1 else 12), "$tyre")
        r.circle(wx, wy, R * 0.58, "$rim")
        r.circle(wx, wy, R * 0.22, "$metal")
        for i in range(6):
            a = math.radians(30 + 60 * i)
            r.circle(wx + R * 0.4 * math.cos(a), wy - R * 0.4 * math.sin(a), max(1.6, R * 0.055), "$rim.shade",
                     stroke="none")
        r.draw("front")
        if k == 1:
            for s in (-1, 1):
                r.rrect(s * (w2 - 11) - 11, -2 * R, 22, 2 * R, 5, "$tyre")
                for i in range(6):
                    r.rrect(s * (w2 - 11) - 9, -2 * R + 6 + i * 14, 18, 4, 1.5, "$dark", stroke="none")
        else:
            for s in (-1, 1):
                r.rrect(s * 27 - 7, -2 * R, 14, 2 * R, 4, "$tyre")
        r.draw()
    part(r, J, "fender")
    ax, R1 = P["a1"], P["R1"]
    r.poly(fender_pts(ax, -R1, R1 + 1, R1 + 7, 4, 176, 8), "$body")
    r.poly(fender_pts(ax, -R1, R1 + 5, R1 + 6.5, 60, 150, 8), "$body.light", stroke="none")
    r.draw("front")
    for s in (-1, 1):
        r.poly(fillet([[s * (w2 - 11) - 13, -2 * R1 - 7], [s * (w2 - 11) + 13, -2 * R1 - 7],
                       [s * (w2 - 11) + 13, -2 * R1 + 2], [s * (w2 - 11) - 13, -2 * R1 + 2]], 2, 3), "$body")
        r.rrect(s * (w2 - 11) - 5, -2 * R1 - 5, 10, 5, 1.5, "$cream")
    r.draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "glass": "#bfe3ff", "cream": "#fff3dc", "tyre": "#575d68", "rim": "#ffd23f",
                "dark": "#4a4f5a", "metal": "#9aa3ad", "smoke": "#e3e7ec", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "glass": "#bfe3ff", "cream": "#fff3dc", "tyre": "#575d68", "rim": "#ffd23f",
               "dark": "#4a4f5a", "metal": "#9aa3ad", "smoke": "#e3e7ec", "line": "#891710"},
    "professional": {"body": "#c94a3f", "glass": "#b9d6ee", "cream": "#eef0f2", "tyre": "#555a63", "rim": "#e2b843",
                     "dark": "#40444b", "metal": "#9b9ea3", "smoke": "#dfe3e8", "line": "#501d19"},
}
VARIANTS = {
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "orange": {"rounded": ("#ff7a2e", "#5a2a10"), "simple": ("#ff9a2e", "#995c1b"),
               "professional": ("#d9843a", "#573417")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull with a cream roof, a big round rear wheel with a yellow rim and a small front "
                   "wheel",
        "simple": "cut-card block cab and hood with a straight chord shade, round wheels with square tread lugs",
        "professional": "real-ratio farm tractor with lugged tyres, yellow rims, a glazed cab, side vents and a "
                        "hood gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tractor", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -1},
                     "wheel_2": {"swap": "front", "z": 2}, "fender": {"swap": "front", "z": 1},
                     "stack": {"swap": "front", "z": 1}, "prop": {"swap": "front"}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} red farm tractor, side view facing right: {LOOK[style]}; a "
                             "grey exhaust stack puffing smoke (steam-preset emitter); front view (cab, hood "
                             f"grille, lamps, tyres either side); colour variants {', '.join(VARIANTS)}. Drives "
                             "with rolling wheels.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "tractor"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tractor-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
