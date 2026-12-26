#!/usr/bin/env python3
"""locomotive (a small steam tank engine) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: cab, boiler, smokebox, chimney, dome, running board, frame, cowcatcher), wheel_1 /
  wheel_2 (the big driving wheels, rear first), wheel_3 / wheel_4 (the small leading wheels under the smokebox),
  each joint on its axle so the drive clip rolls it; rod (the coupling rod over the drivers, in front of them);
  prop (steam puffs over the chimney, emit steam); the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + front view + colour variant.

    python scripts/dev/assets/items/locomotive.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/locomotive.py --style simple --save

Styles differ by shape language: rounded = a toy engine of fat soft blobs (tube boiler, pot chimney, round cab
window, chunky wheels), thick deep ink, one soft shade band; simple = cut-card blocks with small corners, a
faceted dome, square window, straight-chord shades lower right; professional = a longer engine at real ratios
with two domes, a cylinder, spoked wheels, one hard shade + a gloss streak, thin ink.
Vehicle template: side view facing right, front view; drives (items row motion drive); the chimney steams.

Rig coords: front to the right, y down, wheels on y 0, x 0 under the engine's middle.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, bounds, shade_split  # noqa: E402

META = dict(id="locomotive", name="locomotive", emoji="1F682", group="travel_places", subgroup="transport-ground",
            tags=["locomotive", "steam engine", "train", "railway", "engine", "vehicle", "transport"],
            kind="vehicle", template="vehicle_wheeled", drawn="side", main="body", tier=1,
            aliases=["steam locomotive", "steam engine", "train engine"])
REAL_H, REAL_D = 390, 260

SKELETON = {
    "body": (None, "body", 0),
    "wheel_1": ("body", "wheel_1", 1),
    "wheel_2": ("body", "wheel_2", 1),
    "wheel_3": ("body", "wheel_3", 1),
    "wheel_4": ("body", "wheel_4", 1),
    "rod": ("body", None, 2),
    "prop": ("body", "prop", 3),
}
STEAM = {"preset": "steam", "copies": 3, "distance": 1.6}

PROPS = {
    "rounded": {"hx": 116, "R": 25, "r": 14, "wx": (-72, -8, 56, 82), "deck": -56, "fb": -36, "bz": -78,
                "br": 22, "b0": -42, "sb": 70, "b1": 96, "ch": (82, 10, -130), "dome": (22, 13, -112),
                "cab": (-114, -120), "W": 92},
    "simple": {"hx": 124, "R": 24, "r": 14, "wx": (-78, -24, 46, 80), "deck": -56, "fb": -36, "bz": -77,
               "br": 20, "b0": -44, "sb": 76, "b1": 100, "ch": (88, 8, -128), "dome": (20, 11, -108),
               "cab": (-120, -118), "W": 88},
    "professional": {"hx": 136, "R": 23, "r": 12, "wx": (-86, -34, 50, 80), "deck": -54, "fb": -36, "bz": -75,
                     "br": 18, "b0": -48, "sb": 84, "b1": 108, "ch": (96, 6, -124), "dome": (30, 9, -103),
                     "cab": (-128, -116), "W": 84},
}


def joints(P):
    """Joint positions from the proportions: body centre, axles, rod centre, steam over the chimney."""
    R, r, wx = P["R"], P["r"], P["wx"]
    J = {"body": (0, P["bz"]), "rod": ((wx[0] + wx[1]) / 2, -R), "prop": (P["ch"][0], P["ch"][2] - 6)}
    for k, x in enumerate(wx, 1):
        J[f"wheel_{k}"] = (x, -(R if k <= 2 else r))
    return J


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=STEAM if pid == "prop" else None)


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, pts, fill, rad=rad, **kw)


def puff(cx, cy, rad, n):
    """A steam puff: an n-gon (simple: few facets) round (cx, cy)."""
    return [[round(cx + rad * math.cos(2 * math.pi * (i + 0.5) / n), 2),
             round(cy + rad * 0.86 * math.sin(2 * math.pi * (i + 0.5) / n), 2)] for i in range(n)]


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def draw_rounded(r, J, P):
    hx, R, rr, wx, deck, fb = P["hx"], P["R"], P["r"], P["wx"], P["deck"], P["fb"]
    bz, br, b0, sb, b1 = P["bz"], P["br"], P["b0"], P["sb"], P["b1"]
    cx, chw, ct = P["ch"]
    dx, dw, dt = P["dome"]
    c0, roof = P["cab"]
    part(r, J, "body")
    r.rrect(b0 - 6, bz - br, sb - b0 + 12, 2 * br, br, "$body")
    r.rrect(c0, roof + 10, b0 - c0 + 4, deck - roof - 6, 12, "$body")
    rpoly(r, [[c0 - 8, roof + 12], [c0 - 4, roof + 2], [b0 + 4, roof + 2], [b0 + 10, roof + 12]], "$iron", rad=6)
    r.rrect(sb - 6, bz - br - 4, b1 - sb + 6, 2 * br + 8, 14, "$iron")
    rpoly(r, [[cx - chw, bz - br + 2], [cx + chw, bz - br + 2], [cx + chw + 4, ct + 8], [cx + chw + 6, ct],
              [cx - chw - 6, ct], [cx - chw - 4, ct + 8]], "$iron", rad=5)
    r.ellipse(dx, bz - br - 2, dw, bz - br - dt, "$trim")
    r.rrect(-hx + 2, deck - 2, hx + b1 - 2, 12, 6, "$iron")
    r.rrect(wx[0] - R, deck + 6, wx[3] - wx[0] + R, fb - deck - 6, 5, "$iron")
    rpoly(r, [[b1 - 6, deck + 6], [b1 + 4, deck + 6], [hx, -8], [b1 - 6, -8]], "$iron", rad=5)
    r.ellipse(b1 + 2, bz - br - 2, 7, 6, "$lamp")
    r.rrect(-hx - 2, deck, 10, 8, 3, "$metal")
    r.rrect(b0 - 2, bz + br - 9, sb - b0 + 2, 7, 3.5, "$body.shade", stroke="none")
    for x in (b0 + 16, (b0 + sb) / 2 + 10):
        r.rrect(x, bz - br + 3, 7, 2 * br - 6, 3, "$trim", stroke="none")
    r.circle((c0 + b0) / 2 - 2, roof + 34, 12, "$window", stroke="none")
    r.rrect(c0 + 6, deck - 14, b0 - c0 - 8, 7, 3.5, "$body.shade", stroke="none")
    for k in range(2):
        x = b1 + 2 + k * 8
        r.poly([[x, deck + 14 + k * 9], [x + 6, deck + 14 + k * 9], [x + 6, -15], [x, -15]], "$iron.shade",
               stroke="none")
    draw_front_rounded(r, P)
    wheels_round(r, J, P, hub=0.6)
    part(r, J, "rod")
    r.capsule([wx[0], -R], [wx[1], -R], 4, 4, "$metal")
    r.draw("front").draw()
    steam_rounded(r, J, P)


def draw_front_rounded(r, P):
    W, deck, bz, br, roof = P["W"], P["deck"], P["bz"], P["br"], P["cab"][1]
    _cx, chw, ct = P["ch"]
    w2 = W / 2
    r.draw("front")
    rpoly(r, [[-w2 + 2, roof + 4], [w2 - 2, roof + 4], [w2 - 2, deck], [-w2 + 2, deck]], "$body", rad=10)
    r.rrect(-w2 - 4, roof - 2, W + 8, 12, 6, "$iron")
    r.rrect(-w2, deck - 4, W, 14, 6, "$body")
    rpoly(r, [[-w2 * 0.6, deck + 8], [w2 * 0.6, deck + 8], [w2 * 0.8, -8], [-w2 * 0.8, -8]], "$iron", rad=5)
    r.circle(0, bz, br + 4, "$iron")
    rpoly(r, [[-chw, bz - br], [chw, bz - br], [chw + 4, ct + 8], [chw + 6, ct], [-chw - 6, ct],
              [-chw - 4, ct + 8]], "$iron", rad=5)
    r.ellipse(0, bz - br - 3, 7, 6, "$lamp")
    for s in (-1, 1):
        r.circle(s * (w2 - 9), deck + 3, 5, "$metal")
        r.rrect(s * (w2 - 10) - 7, roof + 22, 14, 18, 6, "$window", stroke="none")
    r.circle(0, bz + 1, br - 6, "$iron.shade", stroke="none")
    r.draw()


def wheels_round(r, J, P, hub):
    R, rr, W, deck = P["R"], P["r"], P["W"], P["deck"]
    for k in range(1, 5):
        wx, wy = J[f"wheel_{k}"]
        rad = R if k <= 2 else rr
        part(r, J, f"wheel_{k}").circle(wx, wy, rad, "$tyre").circle(wx, wy, rad * hub, "$wheel", stroke="none")
        r.capsule([wx - rad * hub * 0.62, wy], [wx + rad * hub * 0.62, wy], max(3.2, rad * 0.13), max(3.2, rad * 0.13), "$metal",
                  stroke="none")
        x = (-1 if k % 2 else 1) * (W / 2 - 6)
        r.draw("front").rrect(x - 6, -2 * rad, 12, 2 * rad, 5, "$tyre").draw()


def steam_rounded(r, J, P):
    cx, _chw, ct = P["ch"]
    part(r, J, "prop")
    for x, y, rad in ((cx - 4, ct - 14, 9), (cx + 8, ct - 18, 7)):
        r.circle(x, y, rad + 1.6, "$steam_edge", stroke="none").circle(x, y, rad, "$steam", stroke="none")
    r.draw("front")
    for x, y, rad in ((-5, ct - 14, 9), (7, ct - 18, 7)):
        r.circle(x, y, rad + 1.6, "$steam_edge", stroke="none").circle(x, y, rad, "$steam", stroke="none")
    r.draw()


def chord_shade(r, pts, a, b, fill):
    _lit, dark = shade_split(pts, a, b, least=4)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, J, P):
    hx, R, wx, deck, fb = P["hx"], P["R"], P["wx"], P["deck"], P["fb"]
    bz, br, b0, sb, b1 = P["bz"], P["br"], P["b0"], P["sb"], P["b1"]
    cx, chw, ct = P["ch"]
    dx, dw, dt = P["dome"]
    c0, roof = P["cab"]
    part(r, J, "body")
    boiler = box(b0 - 4, bz - br, sb + 2, bz + br)
    r.rrect(b0 - 4, bz - br, sb - b0 + 6, 2 * br, 3, "$body")
    cab = box(c0, roof + 8, b0, deck)
    r.rrect(c0, roof + 8, b0 - c0, deck - roof - 8, 3, "$body")
    r.poly([[c0 - 8, roof + 10], [c0 - 5, roof], [b0 + 5, roof], [b0 + 8, roof + 10]], "$iron")
    r.rrect(sb, bz - br - 3, b1 - sb, 2 * br + 6, 3, "$iron")
    r.poly([[cx - chw, bz - br + 1], [cx + chw, bz - br + 1], [cx + chw + 2, ct + 8], [cx + chw + 5, ct + 8],
            [cx + chw + 5, ct], [cx - chw - 5, ct], [cx - chw - 5, ct + 8], [cx - chw - 2, ct + 8]], "$iron")
    r.poly([[dx - dw, bz - br + 1], [dx - dw, dt + 5], [dx - dw + 5, dt], [dx + dw - 5, dt], [dx + dw, dt + 5],
            [dx + dw, bz - br + 1]], "$trim")
    r.rrect(-hx + 4, deck - 2, hx + b1 - 4, 10, 1.4, "$iron")
    r.rect(wx[0] - R + 2, deck + 6, wx[3] - wx[0] + R, fb - deck - 6, "$iron")
    r.poly([[b1 - 4, deck + 6], [b1 + 3, deck + 6], [hx, -7], [b1 - 4, -7]], "$iron")
    r.rrect(b1 - 6, bz - br - 9, 12, 8, 1.2, "$lamp")
    r.rect(-hx - 2, deck, 8, 7, "$metal")
    chord_shade(r, boiler, (b0 + 30, bz + br + 1), (sb + 3, bz - 2), "$body.shade")
    chord_shade(r, cab, (c0 + 20, deck + 1), (b0 + 1, roof + 52), "$body.shade")
    for x in (b0 + 14, (b0 + sb) / 2 + 6):
        r.rect(x, bz - br + 2, 7, 2 * br - 4, "$trim", stroke="none")
    win = box(c0 + 16, roof + 16, b0 - 14, roof + 40)
    r.rrect(c0 + 16, roof + 16, b0 - c0 - 30, 24, 2, "$window", stroke="none")
    chord_shade(r, win, (c0 + 30, roof + 41), (b0 - 13, roof + 22), "$window.shade")
    for k in range(2):
        x = b1 + 1 + k * 9
        r.poly([[x, deck + 13 + k * 9], [x + 6.5, deck + 13 + k * 9], [x + 6.5, -12], [x, -12]], "$iron.shade",
               stroke="none")
    draw_front_simple(r, P)
    for k in range(1, 5):
        wxk, wy = J[f"wheel_{k}"]
        rad = R if k <= 2 else P["r"]
        part(r, J, f"wheel_{k}").circle(wxk, wy, rad, "$tyre").circle(wxk, wy, rad * 0.62, "$wheel", stroke="none")
        t = 6.6
        r.rect(wxk - rad * 0.5, wy - t / 2, rad, t, "$metal", stroke="none")
        r.rect(wxk - t / 2, wy - rad * 0.5, t, rad, "$metal", stroke="none")
        x = (-1 if k % 2 else 1) * (P["W"] / 2 - 6)
        r.draw("front").rrect(x - 5, -2 * rad, 10, 2 * rad, 1.5, "$tyre").draw()
    part(r, J, "rod")
    r.rrect(wx[0] - 5, -R - 4, wx[1] - wx[0] + 10, 8, 1.2, "$metal")
    r.draw("front").draw()
    part(r, J, "prop")
    r.poly(puff(cx - 3, ct - 12, 8, 7), "$steam", stroke="none")
    r.poly(puff(cx + 8, ct - 19, 6, 6), "$steam", stroke="none")
    r.draw("front")
    r.poly(puff(-4, ct - 12, 8, 7), "$steam", stroke="none")
    r.poly(puff(7, ct - 19, 6, 6), "$steam", stroke="none")
    r.draw()


def draw_front_simple(r, P):
    W, deck, bz, br, roof = P["W"], P["deck"], P["bz"], P["br"], P["cab"][1]
    _cx, chw, ct = P["ch"]
    w2 = W / 2
    r.draw("front")
    cab = box(-w2 + 2, roof + 4, w2 - 2, deck)
    r.rrect(-w2 + 2, roof + 4, W - 4, deck - roof - 4, 3, "$body")
    chord_shade(r, cab, (-w2 + 10, deck + 1), (w2 - 1, roof + 30), "$body.shade")
    r.poly([[-w2 - 4, roof + 8], [-w2 + 2, roof], [w2 - 2, roof], [w2 + 4, roof + 8]], "$iron")
    r.rect(-w2, deck - 4, W, 12, "$body", r=2)
    r.poly([[-w2 * 0.6, deck + 8], [w2 * 0.6, deck + 8], [w2 * 0.8, -7], [-w2 * 0.8, -7]], "$iron")
    r.poly([[br * 1.1 * math.cos(math.radians(a)), bz + br * 1.1 * math.sin(math.radians(a))]
            for a in range(0, 360, 36)], "$iron")
    r.poly([[-chw, bz - br], [chw, bz - br], [chw + 2, ct + 8], [chw + 5, ct + 8], [chw + 5, ct],
            [-chw - 5, ct], [-chw - 5, ct + 8], [-chw - 2, ct + 8]], "$iron")
    r.rrect(-6, bz - br - 9, 12, 8, 1.2, "$lamp")
    for s in (-1, 1):
        r.rect(s * (w2 - 9) - 4, deck, 8, 7, "$metal")
        r.rrect(s * (w2 - 11) - 6, roof + 16, 12, 18, 2, "$window", stroke="none")
    r.poly([[br * 0.7 * math.cos(math.radians(a)), bz + br * 0.7 * math.sin(math.radians(a))]
            for a in range(0, 360, 45)], "$iron.shade", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    hx, R, wx, deck, fb = P["hx"], P["R"], P["wx"], P["deck"], P["fb"]
    bz, br, b0, sb, b1 = P["bz"], P["br"], P["b0"], P["sb"], P["b1"]
    cx, chw, ct = P["ch"]
    dx, dw, dt = P["dome"]
    c0, roof = P["cab"]
    part(r, J, "body")
    r.rrect(b0 - 4, bz - br, sb - b0 + 6, 2 * br, 4, "$body")
    r.rrect(c0, roof + 6, b0 - c0, deck - roof - 6, 2, "$body")
    r.path(f"M {c0 - 6} {roof + 8} Q {(c0 + b0) / 2} {roof - 6} {b0 + 6} {roof + 8} L {b0 + 6} {roof + 10} "
           f"L {c0 - 6} {roof + 10} Z", "$iron")
    r.rrect(sb, bz - br - 2, b1 - sb, 2 * br + 4, 3, "$iron")
    r.poly([[cx - chw, bz - br + 1], [cx + chw, bz - br + 1], [cx + chw - 1, ct + 6], [cx + chw + 3, ct + 4],
            [cx + chw + 3, ct], [cx - chw - 3, ct], [cx - chw - 3, ct + 4], [cx - chw + 1, ct + 6]], "$iron")
    r.path(f"M {dx - dw - 3} {bz - br + 1} Q {dx - dw} {bz - br - 2} {dx - dw + 1} {dt + 6} Q {dx} {dt - 1} "
           f"{dx + dw - 1} {dt + 6} Q {dx + dw} {bz - br - 2} {dx + dw + 3} {bz - br + 1} Z", "$trim")
    sx = (b0 + dx) / 2 - 6
    r.path(f"M {sx - 8} {bz - br + 1} Q {sx - 7} {bz - br - 6} {sx} {bz - br - 7} Q {sx + 7} {bz - br - 6} "
           f"{sx + 8} {bz - br + 1} Z", "$body")
    r.rrect(-hx + 6, deck - 2, hx + b1 - 6, 7, 1.5, "$iron")
    r.rect(wx[0] - R + 4, deck + 5, wx[3] - wx[0] + R - 4, fb - deck - 5, "$iron")
    r.rrect(wx[2] - 14, deck + 4, 30, 16, 3, "$iron")
    r.poly([[b1 - 2, deck + 5], [b1 + 4, deck + 5], [hx, -6], [b1 - 2, -6]], "$iron")
    r.rrect(b1 - 5, bz - br - 9, 9, 7, 1.5, "$lamp")
    r.rect(-hx, deck - 1, 8, 6, "$metal")
    r.rect(b0, bz + br * 0.45, sb - b0, br * 0.55 - 0.5, "$body.shade", stroke="none")
    r.rrect(b0 + 10, bz - br + 3, sb - b0 - 40, 3.5, 1.7, "$body.light", stroke="none")
    for x in (b0 + 12, (b0 + sb) / 2, sb - 12):
        r.rect(x, bz - br + 1, 3.5, 2 * br - 2, "$trim", stroke="none")
    r.rrect(c0 + 12, roof + 18, 20, 22, 2, "$window")
    r.rrect(c0 + 38, roof + 18, 22, 30, 2, "$window")
    r.poly([[c0 + 14, roof + 34], [c0 + 24, roof + 20], [c0 + 28, roof + 20], [c0 + 18, roof + 34]], "#ffffff",
           stroke="none", opacity=0.7)
    for k in range(2):
        x = b1 + 3 + k * 8
        r.poly([[x, deck + 12 + k * 11], [x + 3.5, deck + 12 + k * 11], [x + 3.5, -10], [x, -10]], "$iron.shade",
               stroke="none")
    draw_front_professional(r, P)
    for k in range(1, 5):
        wxk, wy = J[f"wheel_{k}"]
        rad = R if k <= 2 else P["r"]
        part(r, J, f"wheel_{k}").circle(wxk, wy, rad, "$tyre").circle(wxk, wy, rad * 0.78, "$wheel")
        for i in range(6 if k <= 2 else 4):
            a = math.radians(i * (60 if k <= 2 else 90) + 30)
            r.line([[wxk + rad * 0.2 * math.cos(a), wy + rad * 0.2 * math.sin(a)],
                    [wxk + rad * 0.72 * math.cos(a), wy + rad * 0.72 * math.sin(a)]], "$wheel.shade", 1.8,
                   smooth=False)
        r.circle(wxk, wy, rad * 0.22, "$metal")
        if k <= 2:
            r.path(f"M {wxk + rad * 0.3} {wy + rad * 0.62} A {rad * 0.7} {rad * 0.7} 0 0 1 {wxk - rad * 0.3} "
                   f"{wy + rad * 0.62} Z", "$wheel.shade", stroke="none")
        x = (-1 if k % 2 else 1) * (P["W"] / 2 - 5)
        r.draw("front").rrect(x - 4, -2 * rad, 8, 2 * rad, 2, "$tyre").draw()
    part(r, J, "rod")
    r.rrect(wx[0] - 4, -R - 3, wx[1] - wx[0] + 8, 6, 3, "$metal")
    r.draw("front").draw()
    part(r, J, "prop")
    r.ellipse(cx - 3, ct - 11, 8, 6, "$steam", stroke="none")
    r.ellipse(cx + 6, ct - 19, 6, 5, "$steam", stroke="none")
    r.draw("front")
    r.ellipse(-3, ct - 11, 8, 6, "$steam", stroke="none")
    r.ellipse(6, ct - 19, 6, 5, "$steam", stroke="none")
    r.draw()


def draw_front_professional(r, P):
    W, deck, bz, br, roof = P["W"], P["deck"], P["bz"], P["br"], P["cab"][1]
    _cx, chw, ct = P["ch"]
    w2 = W / 2
    r.draw("front")
    r.rrect(-w2 + 2, roof + 6, W - 4, deck - roof - 6, 2, "$body")
    r.path(f"M {-w2 - 3} {roof + 8} Q 0 {roof - 4} {w2 + 3} {roof + 8} L {w2 + 3} {roof + 10} L {-w2 - 3} "
           f"{roof + 10} Z", "$iron")
    r.rect(-w2, deck - 3, W, 10, "$body")
    r.poly([[-w2 * 0.55, deck + 7], [w2 * 0.55, deck + 7], [w2 * 0.75, -6], [-w2 * 0.75, -6]], "$iron")
    r.circle(0, bz, br + 3, "$iron")
    r.poly([[-chw, bz - br], [chw, bz - br], [chw - 1, ct + 6], [chw + 3, ct + 4], [chw + 3, ct], [-chw - 3, ct],
            [-chw - 3, ct + 4], [-chw + 1, ct + 6]], "$iron")
    r.rrect(-4.5, bz - br - 9, 9, 7, 1.5, "$lamp")
    for s in (-1, 1):
        r.circle(s * (w2 - 8), deck + 2, 4, "$metal")
        r.rrect(s * (w2 - 10) - 6, roof + 16, 12, 18, 2, "$window")
    r.rect(-w2 + 2, deck - 14, W - 4, 11, "$body.shade", stroke="none")
    r.circle(0, bz, br - 3, "$iron.light")
    r.ellipse(-4, bz - 6, 4, 2, "#ffffff", rotate=-30, stroke="none", opacity=0.6)
    r.draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "iron": "#5d636e", "trim": "#ffd23f", "tyre": "#555a63", "wheel": "#e8443a",
                "metal": "#d7dde4", "window": "#bfe3ff", "lamp": "#ffd23f", "steam": "#f4f6fa",
                "steam_edge": "#adb7c4", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "iron": "#5d636e", "trim": "#ffd23f", "tyre": "#555a63", "wheel": "#e8443a",
               "metal": "#b8c4d2", "window": "#bfe3ff", "lamp": "#ffd23f", "steam": "#c9d0da", "line": "#891710"},
    "professional": {"body": "#c94a3f", "iron": "#5a5f68", "trim": "#e2b843", "tyre": "#555a63",
                     "wheel": "#c94a3f", "metal": "#c4cad1", "window": "#b9d6ee", "lamp": "#e2b843",
                     "steam": "#c4cad1", "line": "#501d19"},
}
GREEN = {"rounded": {"body": "#5cc46a", "wheel": "#5cc46a", "line": "#1f4a24"},
         "simple": {"body": "#5cc46a", "wheel": "#5cc46a", "line": "#2e6e38"},
         "professional": {"body": "#4e9a58", "wheel": "#4e9a58", "line": "#1f3e23"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a toy engine of fat soft blobs: tube boiler, pot chimney, round cab window, chunky wheels",
        "simple": "a cut-card engine of crisp blocks: square cab window, faceted dome, straight-chord shades",
        "professional": "a tidy tank engine at real ratios: two domes, a cylinder, spoked driving wheels with "
                        "counterweights, a gloss streak on the boiler"}


def build(style: str) -> Rig:
    """One style of the locomotive: the shared skeleton and metadata, that style's drawing."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Locomotive", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("front", {pid: {"swap": "front", **({"z": -1} if pid.startswith("wheel") else {})} for pid in SKELETON})
    # wheels stand on y 0 and x 0 sits under the middle by construction (ground() cannot move path shapes)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": int(round(REAL_H * (x1 - x0) / (y1 - y0), -1)), "d": REAL_D})
    r.variant("colour", "green", colours=GREEN[style])
    r.data["description"] = (f"{style.capitalize()} red steam locomotive (tank engine), side view facing right: "
                             f"{LOOK[style]}; front view (smokebox door, chimney, buffers, cowcatcher); drives with "
                             "rolling wheels (wheel_1 / wheel_2 drivers, wheel_3 / wheel_4 leading wheels) and a "
                             "coupling rod; steam puffs rise from the chimney (emit steam); colour variant green.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "batch9", "locomotive"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"locomotive-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
