#!/usr/bin/env python3
""""bicycle" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the frame, saddle, handlebar) + wheel_1 (rear axle) + wheel_2 (front axle) + crank
  (chainring, crank arms and pedals about the bottom bracket; std wheel_3 so the drive clip turns it with the
  wheels) + stand (kickstand, pivot behind the bottom bracket) + seat / grip (drawing-less spots: a rider sits on
  the saddle, hands on the grip), the same in every style;
- ``PROPS``: proportions per style (tyre radius and width, axles, bottom bracket, seat cluster, head tube, saddle,
  handlebar, tube width, front-view widths);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded chunky pill tubes on fat tyres, simple straight
  cut-card tubes with mitred joints, professional thin real-ratio frame with spokes) plus the front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (ride, parked) + colour variants.

    python scripts/dev/assets/items/bicycle.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/bicycle.py --style simple --save

Vehicle template: drawn side facing right, wheels as parts that spin about their axles (drive clip), front view
as swaps (the wheels' front drawings are empty: the head-on tyre is drawn on the body, so it never spins as a
slab). Real size: an adult city bike, 105 cm to the bar / saddle, 175 cm long, 60 cm across the bar.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, thick  # noqa: E402

META = dict(id="bicycle", name="bicycle", emoji="1F6B2", group="travel_places", subgroup="transport-ground",
            tags=["bicycle", "bike", "cycle", "vehicle", "transport", "cycling", "road"], kind="vehicle",
            template="vehicle_wheeled", size_cm={"h": 105, "w": 175, "d": 60}, drawn="side", main="frame",
            tier=1, aliases=["bike", "push bike", "pedal bike", "cycle"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "crank": ("body", 2, "wheel_3"), "stand": ("body", 1, None), "seat": ("body", 3, None),
            "grip": ("body", 3, None)}

PROPS = {
    "rounded": {"R": 39, "tw": 12, "a1": -50, "a2": 52, "bb": (-4, -34), "st": (-18, -78), "ht": (33, -80),
                "hk": 0.30, "sd": (-22, -94), "sw": 15, "sk": 0.26, "gp": (17, -100), "T": 10, "cr": 15,
                "ring": 12, "FW": 30, "FP": 20},
    "simple": {"R": 36, "tw": 8, "a1": -56, "a2": 56, "bb": (-7, -31), "st": (-24, -80), "ht": (36, -83),
               "hk": 0.30, "sd": (-27, -94), "sw": 15, "sk": 0.24, "gp": (24, -99), "T": 7, "cr": 15,
               "ring": 10, "FW": 30, "FP": 18},
    "professional": {"R": 37, "tw": 5.5, "a1": -57, "a2": 57, "bb": (-10, -29), "st": (-26, -81),
                     "ht": (38, -85), "hk": 0.30, "sd": (-30, -94), "sw": 14, "sk": 0.22, "gp": (27, -98),
                     "T": 5.4, "cr": 15, "ring": 9.5, "FW": 30, "FP": 17},
}
STAND_DOWN = -82


def lerp(a, b, k):
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)


def geom(P):
    """Key frame points shared by the side drawing: axles, head-tube bottom, stem top, seat-post top, stand tip."""
    R = P["R"]
    ax1, ax2 = (P["a1"], -R), (P["a2"], -R)
    ht = P["ht"]
    hb = lerp(ht, ax2, P["hk"])
    stem = lerp(ht, ax2, -P["sk"])
    st, sd = P["st"], P["sd"]
    post = (sd[0] + 1, sd[1] + 3)
    piv = (P["bb"][0] - 10, P["bb"][1] - 1)
    return {"ax1": ax1, "ax2": ax2, "hb": hb, "stem": stem, "post": post, "piv": piv, "st": st, "ht": ht,
            "bb": P["bb"], "sd": sd}


def joints(P):
    G = geom(P)
    return {"body": (0, -P["R"]), "wheel_1": G["ax1"], "wheel_2": G["ax2"], "crank": G["bb"], "stand": G["piv"],
            "seat": (G["sd"][0], G["sd"][1] - 5), "grip": P["gp"]}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def stand_tip(P, G, length):
    """The kickstand's rest tip: along the chain stay, back towards the rear axle."""
    p, a = G["piv"], G["ax1"]
    d = math.dist(p, a)
    return (p[0] + (a[0] - p[0]) / d * length, p[1] + (a[1] - p[1]) / d * length)


def spots(r, J):
    for pid in ("seat", "grip"):
        part(r, J, pid)


def draw_rounded(r, J, P):
    G = geom(P)
    T, R, tw = P["T"], P["R"], P["tw"]
    h = T / 2
    part(r, J, "body")
    for a, b in ((G["bb"], G["hb"]), (G["st"], G["ht"]), (G["bb"], G["st"]), (G["bb"], G["ax1"]),
                 (G["st"], G["ax1"]), (G["hb"], G["ht"])):
        r.capsule(a, b, h, fill="$frame")
    r.capsule(G["hb"], G["ax2"], h * 0.9, fill="$frame")
    r.capsule(G["st"], G["post"], h * 0.75, fill="$metal")
    r.capsule(G["ht"], G["stem"], h * 0.8, fill="$metal")
    r.capsule(G["stem"], P["gp"], h * 0.8, fill="$metal")
    r.capsule((P["gp"][0] + 2, P["gp"][1] + 1), (P["gp"][0] - 8, P["gp"][1] + 3), h, fill="$grip")
    sd, sw = G["sd"], P["sw"]
    r.poly(even(fillet([[sd[0] - sw, sd[1] - 5], [sd[0] + sw, sd[1] - 2], [sd[0] + sw - 3, sd[1] + 3],
                        [sd[0] - sw, sd[1] + 4]], [5, 4, 3, 4], 6), 2.5), "$grip", smooth=True)
    r.capsule(lerp(G["bb"], G["hb"], 0.25), lerp(G["bb"], G["hb"], 0.72), h * 0.45, fill="$frame.shade",
              stroke="none")
    r.circle(G["ax1"][0], G["ax1"][1], 4.5, "$metal", stroke="none")
    r.circle(G["ax2"][0], G["ax2"][1], 4.5, "$metal", stroke="none")
    FW, FP, bb = P["FW"], P["FP"], P["bb"]
    r.draw("front")
    r.capsule((0, -2 * R + 4), (0, -4), 6.5, fill="$tyre")
    r.capsule((-8, G["hb"][1]), (-6, -R), 3.2, fill="$frame").capsule((8, G["hb"][1]), (6, -R), 3.2,
                                                                         fill="$frame")
    r.capsule((0, G["ht"][1]), (0, G["hb"][1]), h, fill="$frame")
    r.capsule((0, G["ht"][1]), (0, P["gp"][1] + 2), h * 0.8, fill="$metal")
    r.capsule((-FW + 6, P["gp"][1]), (FW - 6, P["gp"][1]), h * 0.8, fill="$metal")
    r.capsule((-FW, P["gp"][1] + 1), (-FW + 9, P["gp"][1] + 1), h, fill="$grip")
    r.capsule((FW, P["gp"][1] + 1), (FW - 9, P["gp"][1] + 1), h, fill="$grip")
    r.capsule((-8, sd[1] - 1), (8, sd[1] - 1), 4.5, fill="$grip")
    r.capsule((-FP + 6, bb[1]), (FP - 6, bb[1]), 3, fill="$metal")
    r.rrect(-FP - 2, bb[1] - 3, 9, 6, 3, "$grip").rrect(FP - 7, bb[1] - 3, 9, 6, 3, "$grip")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.ring(wx, wy, R, R - tw, "$tyre")
        for ang in (0, 90):
            c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            r.capsule((wx - c * (R - tw + 1), wy - s * (R - tw + 1)), (wx + c * (R - tw + 1), wy + s * (R - tw + 1)),
                      2.4, fill="$metal", stroke="none")
        r.circle(wx, wy, 7, "$metal", stroke="none")
        r.draw("front").draw()
    part(r, J, "stand")
    tip = stand_tip(P, G, 32)
    r.capsule(G["piv"], tip, 3, fill="$metal")
    r.draw("front").draw()
    r.draw("down@front")
    r.capsule((2, bb[1]), (14, 0 - 3), 3, fill="$metal")
    r.draw()
    part(r, J, "crank")
    bx, by = G["bb"]
    r.circle(bx, by, P["ring"], "$metal")
    r.capsule((bx, by), (bx + P["cr"] * 0.5, by + P["cr"] * 0.87), 3.2, fill="$metal")
    px, py = bx + P["cr"] * 0.5, by + P["cr"] * 0.87
    r.rrect(px - 7, py - 3, 14, 6, 3, "$grip")
    r.circle(bx, by, 4, "$frame.shade", stroke="none")
    r.draw("front").draw()
    spots(r, J)


def draw_simple(r, J, P):
    G = geom(P)
    T, R, tw = P["T"], P["R"], P["tw"]
    part(r, J, "body")
    r.poly(thick([G["ax1"], G["bb"], G["hb"], G["ht"], G["st"], G["ax1"]], T, join="mitre", cap="butt"),
           "$frame")
    r.poly(thick([G["bb"], G["st"]], T, join="mitre", cap="butt"), "$frame")
    r.poly(thick([G["hb"], G["ax2"]], T * 0.85, join="mitre", cap="round"), "$frame")
    r.poly(thick([G["st"], G["post"]], T * 0.75, join="mitre", cap="butt"), "$metal")
    r.poly(thick([G["ht"], G["stem"], P["gp"]], T * 0.8, join="mitre", cap="butt"), "$metal")
    gx, gy = P["gp"]
    r.poly(fillet([[gx + 1, gy - 3.5], [gx - 10, gy - 2.5], [gx - 10, gy + 4.5], [gx + 1, gy + 3.5]],
                  1.5, 3), "$grip")
    sd, sw = G["sd"], P["sw"]
    r.poly(fillet([[sd[0] - sw, sd[1] - 5], [sd[0] + sw, sd[1] - 2], [sd[0] + sw - 4, sd[1] + 3],
                   [sd[0] - sw + 2, sd[1] + 4]], [2, 2, 1.5, 1.5], 3), "$grip")
    b0, b1 = lerp(G["bb"], G["hb"], 0.18), lerp(G["bb"], G["hb"], 0.82)
    dx, dy = b1[0] - b0[0], b1[1] - b0[1]
    n = math.hypot(dx, dy)
    nx, ny = dy / n, -dx / n
    if ny < 0:
        nx, ny = -nx, -ny
    r.poly([[b0[0], b0[1]], [b1[0], b1[1]], [b1[0] + nx * T * 0.42, b1[1] + ny * T * 0.42],
            [b0[0] + nx * T * 0.42, b0[1] + ny * T * 0.42]], "$frame.shade", stroke="none")
    FW, FP, bb = P["FW"], P["FP"], P["bb"]
    r.draw("front")
    r.rrect(-5, -2 * R, 10, 2 * R, 2, "$tyre")
    r.poly([[-9, G["hb"][1]], [-5, G["hb"][1]], [-4, -R], [-7, -R]], "$frame")
    r.poly([[9, G["hb"][1]], [5, G["hb"][1]], [4, -R], [7, -R]], "$frame")
    r.rrect(-T / 2, G["ht"][1], T, G["hb"][1] - G["ht"][1] + 2, 1, "$frame")
    r.rrect(-T * 0.4, gy, T * 0.8, G["ht"][1] - gy + 2, 1, "$metal")
    r.rrect(-FW + 8, gy - T * 0.4, 2 * FW - 16, T * 0.8, 1, "$metal")
    r.rrect(-FW, gy - 3.5, 10, 7, 1, "$grip").rrect(FW - 10, gy - 3.5, 10, 7, 1, "$grip")
    r.rrect(-8, sd[1] - 5, 16, 8, 2, "$grip")
    r.rrect(-FP + 6, bb[1] - 2.5, 2 * FP - 12, 5, 1, "$metal")
    r.rrect(-FP - 2, bb[1] - 3, 9, 6, 0.8, "$grip").rrect(FP - 7, bb[1] - 3, 9, 6, 0.8, "$grip")
    r.rrect(0, -2 * R + 4, 5, 2 * R - 8, 1, "$tyre.shade", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.ring(wx, wy, R, R - tw, "$tyre")
        for ang in (0, 60, 120):
            c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            ri = R - tw + 0.5
            r.poly(thick([(wx - c * ri, wy - s * ri), (wx + c * ri, wy + s * ri)], 4.8, cap="butt"), "$metal",
                   stroke="none")
        r.circle(wx, wy, 6, "$metal", stroke="none")
        r.draw("front").draw()
    part(r, J, "stand")
    tip = stand_tip(P, G, 29)
    r.poly(thick([G["piv"], tip], 5, cap="butt"), "$metal")
    r.draw("front").draw()
    r.draw("down@front")
    r.poly(thick([(2, bb[1]), (13, -1)], 5, cap="butt"), "$metal")
    r.draw()
    part(r, J, "crank")
    bx, by = G["bb"]
    ring = [[bx + P["ring"] * math.cos(math.radians(a)), by + P["ring"] * math.sin(math.radians(a))]
            for a in range(0, 360, 45)]
    r.poly(ring, "$metal")
    px, py = bx + P["cr"] * 0.5, by + P["cr"] * 0.87
    r.poly(thick([(bx, by), (px, py)], 5, cap="butt"), "$metal")
    r.rrect(px - 7, py - 3, 14, 6, 0.8, "$grip")
    r.circle(bx, by, 3.2, "$frame.shade", stroke="none")
    r.draw("front").draw()
    spots(r, J)


def draw_professional(r, J, P):
    G = geom(P)
    T, R, tw = P["T"], P["R"], P["tw"]
    part(r, J, "body")
    r.poly(thick([G["ax1"], G["bb"], G["hb"], G["ht"], G["st"], G["ax1"]], T, join="mitre", cap="round"),
           "$frame")
    r.poly(thick([G["bb"], G["st"]], T, join="mitre", cap="butt"), "$frame")
    r.poly(thick([G["hb"], lerp(G["hb"], G["ax2"], 0.55), (G["ax2"][0] + 2, G["ax2"][1] - 1)], T * 0.8,
                 join="round", cap="round"), "$frame")
    r.poly(thick([G["hb"], G["ht"]], T * 1.35, cap="butt"), "$frame")
    r.poly(thick([G["st"], G["post"]], T * 0.7, cap="butt"), "$metal")
    gx, gy = P["gp"]
    r.poly(thick([G["ht"], G["stem"], (G["stem"][0] - 3, G["stem"][1] - 2), (gx + 5, gy - 1), (gx, gy)],
                 T * 0.7, join="round", cap="butt"), "$metal")
    r.poly(fillet([[gx + 1, gy - 2.6], [gx - 10, gy - 2], [gx - 10, gy + 3.2], [gx + 1, gy + 2.6]], 1.2, 3),
           "$grip")
    sd, sw = G["sd"], P["sw"]
    r.poly(even(fillet([[sd[0] - sw, sd[1] - 4], [sd[0] - 2, sd[1] - 3.5], [sd[0] + sw, sd[1] - 1],
                        [sd[0] + sw - 2, sd[1] + 1.5], [sd[0] - sw + 3, sd[1] + 3]], [3, 3, 2, 2, 3], 4), 2),
           "$grip", smooth=True)
    r.poly([[sd[0] - sw + 3, sd[1] - 3.2], [sd[0] + 2, sd[1] - 2.9], [sd[0] + 2, sd[1] - 0.5],
            [sd[0] - sw + 4, sd[1] - 0.6]], "$grip.light", stroke="none")
    b0, b1 = lerp(G["bb"], G["hb"], 0.12), lerp(G["bb"], G["hb"], 0.85)
    dx, dy = b1[0] - b0[0], b1[1] - b0[1]
    n = math.hypot(dx, dy)
    nx, ny = dy / n, -dx / n
    if ny < 0:
        nx, ny = -nx, -ny
    k0, k1 = T * 0.02, T * 0.47
    r.poly([[b0[0] + nx * k0, b0[1] + ny * k0], [b1[0] + nx * k0, b1[1] + ny * k0],
            [b1[0] + nx * k1, b1[1] + ny * k1], [b0[0] + nx * k1, b0[1] + ny * k1]], "$frame.shade",
           stroke="none")
    t0, t1 = lerp(G["st"], G["ht"], 0.15), lerp(G["st"], G["ht"], 0.6)
    r.poly([[t0[0], t0[1] - T * 0.4], [t1[0], t1[1] - T * 0.4], [t1[0], t1[1] + T * 0.06],
            [t0[0], t0[1] + T * 0.06]], "$frame.light", stroke="none")
    r.circle(G["ax1"][0], G["ax1"][1], 3, "$metal")
    r.circle(G["ax2"][0], G["ax2"][1], 3, "$metal")
    FW, FP, bb = P["FW"], P["FP"], P["bb"]
    r.draw("front")
    r.rrect(-3.2, -2 * R, 6.4, 2 * R, 3, "$tyre")
    r.poly(thick([(-6.5, G["hb"][1]), (-3.8, -R)], 3, cap="round"), "$frame")
    r.poly(thick([(6.5, G["hb"][1]), (3.8, -R)], 3, cap="round"), "$frame")
    r.rrect(-T * 0.7, G["ht"][1], T * 1.4, G["hb"][1] - G["ht"][1] + 2, 1, "$frame")
    r.rrect(-1.6, G["ht"][1] - 6, 3.2, 12, 1, "$frame.light", stroke="none")
    r.rrect(-T * 0.35, gy, T * 0.7, G["ht"][1] - gy + 2, 1, "$metal")
    r.poly(thick([(-FW + 9, gy + 1), (-12, gy - 1), (12, gy - 1), (FW - 9, gy + 1)], T * 0.7, join="round",
                 cap="butt"), "$metal")
    r.rrect(-FW, gy - 2.6, 10, 5.6, 1.5, "$grip").rrect(FW - 10, gy - 2.6, 10, 5.6, 1.5, "$grip")
    r.rrect(-7, sd[1] - 4.5, 14, 6.5, 3, "$grip")
    r.rrect(-FP + 5, bb[1] - 1.8, 2 * FP - 10, 3.6, 1, "$metal")
    r.rrect(-FP - 2, bb[1] - 2.5, 8, 5, 1, "$grip").rrect(FP - 6, bb[1] - 2.5, 8, 5, 1, "$grip")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.ring(wx, wy, R, R - tw, "$tyre")
        r.ring(wx, wy, R - tw, R - tw - 2.6, "$metal")
        ri = R - tw - 2
        for i in range(6):
            a = math.radians(i * 30 + 15)
            c, s = math.cos(a), math.sin(a)
            r.capsule((wx - c * ri, wy - s * ri), (wx + c * ri, wy + s * ri), 1.2, fill="$spoke", stroke="none")
        r.circle(wx, wy, 4.5, "$metal")
        r.ellipse(wx - R * 0.55, wy - R * 0.62, 5, 1.4, "#ffffff", rotate=-42, stroke="none", opacity=0.75)
        r.draw("front").draw()
    part(r, J, "stand")
    tip = stand_tip(P, G, 30)
    r.poly(thick([G["piv"], tip], 3.2, cap="round"), "$metal")
    r.draw("front").draw()
    r.draw("down@front")
    r.poly(thick([(2, bb[1]), (13, -1.5)], 3.2, cap="round"), "$metal")
    r.draw()
    part(r, J, "crank")
    bx, by = G["bb"]
    r.circle(bx, by, P["ring"], "$metal")
    r.ring(bx, by, P["ring"] - 2.2, P["ring"] - 4.6, "$metal.shade", stroke="none")
    px, py = bx + P["cr"] * 0.5, by + P["cr"] * 0.87
    r.poly(thick([(bx, by), (px, py)], 3.4, cap="round"), "$metal")
    r.rrect(px - 6, py - 2.2, 12, 4.4, 1, "$grip")
    r.circle(bx, by, 2.4, "$metal.shade", stroke="none")
    r.draw("front").draw()
    spots(r, J)


COLOURS = {
    "rounded": {"frame": "#3d8bff", "tyre": "#575d68", "metal": "#d7dde4", "grip": "#5d636e",
                "line": "#143468"},
    "simple": {"frame": "#3d8bff", "tyre": "#575d68", "metal": "#b8c4d2", "grip": "#5d636e", "line": "#25549a"},
    "professional": {"frame": "#3a7cc4", "tyre": "#555a63", "metal": "#c4cad1", "grip": "#555a63",
                     "spoke": "#aeb5bf", "line": "#173250"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "black": {"rounded": ("#454b56", "#1b1e23"), "simple": ("#454b56", "#22252a"),
              "professional": ("#434852", "#1b1e23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky pill tubes on fat toy tyres with four fat spokes and a bean saddle",
        "simple": "straight cut-card tubes with mitred joins, an octagon chainring and three-bar spokes",
        "professional": "thin real-ratio diamond frame, spoked wheels with silver rims, swept bar, top-tube gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bicycle", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.mark("seat", use="astride").mark("grip", use="hold")
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front"}, "wheel_2": {"swap": "front"},
                     "crank": {"swap": "front"}, "stand": {"swap": "front"}})
    r.state("ride", {"stand": {"rotate": 0}})
    r.state("parked", {"stand": {"rotate": STAND_DOWN}})
    r.state("ride@front", {"stand": {"swap": "front", "rotate": 0}})
    r.state("parked@front", {"stand": {"swap": "down@front", "rotate": 0}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"frame": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} blue bicycle, side view facing right: {LOOK[style]}; front "
                             f"view (head-on tyre, fork, wide bar with grips, pedals); colour variants "
                             f"{', '.join(VARIANTS)}. States ride / parked swing the kickstand down to the ground; "
                             "drives with spinning wheels and the crank turning. Spots: seat (a rider attaches "
                             "with part seat), grip (hands on the bar).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "bicycle"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bicycle-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
