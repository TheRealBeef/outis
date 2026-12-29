#!/usr/bin/env python3
"""Tram car in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets): a single heritage car on two axles, unlike ``tram`` (a long modern tram).

- ``SKELETON``: body (root: the car body and its raised lantern roof) + truck (the underframe with both fenders) +
  wheel_1 (rear axle) + wheel_2 (front axle) + windows (the saloon and end panes) + door (front platform) + door_2
  (rear platform; each folds against its outer post) + pole (the trolley pole, joint at its roof base, trails back);
- ``PROPS``: proportions per style (half length, platforms, window band, roof lines, wheels, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states (closed, open, on) + colours.

    python scripts/dev/assets/items/tram_car.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/tram_car.py --style simple --save

Rig coords: y down, ground (rail top) at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, even, fillet, shade_split  # noqa: E402

META = dict(id="tram_car", name="tram car", emoji="1F68B", group="travel_places", subgroup="transport-ground",
            tags=["tram car", "tram", "streetcar", "trolley", "heritage tram", "rail", "vehicle", "transport", "city"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 460, "w": 920, "d": 230}, drawn="side",
            main="body", tier=2, aliases=["heritage tram", "vintage tram", "trolley car", "old tram"])

SKELETON = {"body": (None, 0, "body"), "truck": ("body", -3, None), "pole": ("body", -2, None),
            "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"), "windows": ("body", 1, None),
            "door": ("body", 2, "door"), "door_2": ("body", 3, None)}

# hl half length; d0 / d1 the platform doorway; sk body underside; wb / wt window band; ev eaves; dk deck roof top;
# top lantern roof top; lh half the lantern's length; ax half the wheelbase; pole px -> (tx, ty); fw half the front.
PROPS = {
    "rounded": {"hl": 124, "d0": 78, "d1": 102, "sk": -26, "wb": -58, "wt": -87, "ev": -95, "dk": -108, "top": -121,
                "lh": 78, "ax": 42, "R": 17, "n": 3, "px": 18, "tx": -84, "ty": -156, "fw": 43},
    "simple": {"hl": 134, "d0": 88, "d1": 111, "sk": -24, "wb": -57, "wt": -86, "ev": -94, "dk": -105, "top": -118,
               "lh": 88, "ax": 44, "R": 15, "n": 4, "px": 18, "tx": -92, "ty": -156, "fw": 41},
    "professional": {"hl": 144, "d0": 98, "d1": 121, "sk": -18, "wb": -56, "wt": -86, "ev": -93, "dk": -103,
                     "top": -115, "lh": 98, "ax": 42, "R": 13, "n": 5, "px": 18, "tx": -100, "ty": -156, "fw": 38},
}
FOLD = 0.2


def joints(P):
    return {"body": (0.0, 0.0), "truck": (0.0, P["sk"]), "pole": (P["px"], P["top"] - 2),
            "wheel_1": (-P["ax"], -P["R"]), "wheel_2": (P["ax"], -P["R"]),
            "windows": (0.0, (P["wt"] + P["wb"]) / 2),
            "door": (P["d1"], (P["wt"] + P["sk"]) / 2), "door_2": (-P["d1"], (P["wt"] + P["sk"]) / 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def panes(x0, x1, n, gap):
    """n equal panes between x0 and x1: [(x, w), ...]."""
    w = (x1 - x0 - gap * (n - 1)) / n
    return [(x0 + i * (w + gap), w) for i in range(n)]


def lamp_at(P, front=False):
    return (0.0, -41.0) if front else (P["hl"] + 1.0, -41.0)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def spoly(r, pts, fill, rad, **kw):
    return r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def both(r, name, draw):
    """The plain drawing with day glass and its lamp-lit twin (state on): draw(glass)."""
    draw("$window")
    r.draw(name)
    draw("$lit")
    r.draw()


def draw_rounded(r, J, P):
    hl, sk, wb, wt, ev, dk, top, lh, fw, R = (P[k] for k in ("hl", "sk", "wb", "wt", "ev", "dk", "top", "lh", "fw", "R"))
    part(r, J, "truck")
    r.rrect(-hl - 8, sk - 8, 2 * hl + 16, 13, 6.5, "$metal")
    r.draw("front").rrect(-fw - 1, sk - 7, 2 * fw + 2, 14, 7, "$metal").draw()
    part(r, J, "pole")
    r.capsule(J["pole"], (P["tx"], P["ty"] + 4), 5, 4.4, fill="$metal")
    r.circle(P["tx"], P["ty"] + 6, 7, "$metal")
    r.rrect(P["px"] - 14, top - 7, 28, 14, 7, "$metal")
    r.draw("front").capsule((0, top), (0, P["ty"] + 5), 5.5, 5, fill="$metal")
    r.circle(0, P["ty"] + 7, 7, "$metal").rrect(-13, top - 7, 26, 14, 7, "$metal").draw()
    part(r, J, "body")

    def shell(w, half_lantern):
        r.rrect(-half_lantern, top, 2 * half_lantern, dk - top + 14, 10, "$roof")
        r.rrect(-w, ev - 4, 2 * w, sk - ev + 4, 15, "$body")
        r.rrect(-w + 5, ev, 2 * w - 10, wb - ev + 7, 5, "$cream", stroke="none")
        r.rrect(-w - 4, dk, 2 * w + 8, ev - dk + 5, 9, "$roof")
        r.rrect(-w + 7, sk - 9, 2 * w - 14, 6, 3, "$body.shade", stroke="none")

    shell(hl, lh)
    for s in (1, -1):
        r.rrect(min(s * P["d0"], s * P["d1"]), wt - 2, P["d1"] - P["d0"], sk - 4 - wt, 5, "$dark", stroke="none")
        r.circle(s * lamp_at(P)[0], lamp_at(P)[1], 8, "$metal")
    r.ellipse(lamp_at(P)[0] + 2, lamp_at(P)[1], 4.4, 5.4, "$cream", stroke="none")
    r.draw("front")
    shell(fw, fw - 13)
    r.circle(*lamp_at(P, True), 11, "$metal", stroke="none").circle(*lamp_at(P, True), 7.5, "$cream", stroke="none")
    r.draw()
    part(r, J, "windows")

    def glass(fill):
        for x, w in panes(-P["d0"] + 9, P["d0"] - 9, P["n"], 9):
            r.rrect(x, wt, w, wb - wt, 8, fill, stroke="none")
        for s in (1, -1):
            a, b = sorted((s * (P["d1"] + 6), s * (hl - 6)))
            r.rrect(a, wt, b - a, wb - wt, 4.5, fill, stroke="none")

    def front(fill):
        for x, w in panes(-fw + 9, fw - 9, 2, 8):
            r.rrect(x, wt, w, wb - wt, 8, fill, stroke="none")

    both(r, "lit", glass)
    r.draw("front")
    front("$window")
    r.draw("lit@front")
    front("$lit")
    r.draw()
    for pid, s in (("door", 1), ("door_2", -1)):
        part(r, J, pid)
        x = min(s * P["d0"], s * P["d1"])
        w = P["d1"] - P["d0"]

        def leaf(fill, x=x, w=w):
            r.rrect(x, wt - 2, w, sk - 4 - wt, 5, "$wood", stroke="none")
            r.rrect(x + 5, wt + 4, w - 10, 28, 5, fill, stroke="none")

        both(r, "lit", leaf)
        r.draw("front").draw("lit@front").draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.55, "$metal", stroke="none")
        r.capsule((wx - R * 0.32, wy), (wx + R * 0.32, wy), 3.4, fill="$tyre", stroke="none")
        r.draw("front").rrect(s * (fw - 14) - 7, -2 * R, 14, 2 * R, 5, "$tyre").draw()


def draw_simple(r, J, P):
    hl, sk, wb, wt, ev, dk, top, lh, fw, R = (P[k] for k in ("hl", "sk", "wb", "wt", "ev", "dk", "top", "lh", "fw", "R"))
    part(r, J, "truck")
    r.rect(-hl - 8, sk - 7, 2 * hl + 16, 12, "$metal", r=1.5)
    r.draw("front").rect(-fw - 1, sk - 7, 2 * fw + 2, 12, "$metal", r=2).draw()
    part(r, J, "pole")
    x0, y0 = J["pole"]
    tx, ty = P["tx"], P["ty"]
    r.poly([(x0 - 2, y0 - 3), (x0 + 3, y0 + 4), (tx + 1, ty + 9), (tx - 1, ty + 4)], "$metal")
    r.rect(tx - 6, ty, 11, 11, "$metal", r=1.5)
    r.poly([(x0 - 14, top + 3), (x0 - 9, top - 7), (x0 + 9, top - 7), (x0 + 14, top + 3)], "$metal")
    r.draw("front").poly([(-3.6, top), (3.6, top), (2.8, ty + 4), (-2.8, ty + 4)], "$metal")
    r.rect(-5.5, ty, 11, 11, "$metal", r=1.5)
    r.poly([(-14, top + 3), (-9, top - 7), (9, top - 7), (14, top + 3)], "$metal").draw()
    part(r, J, "body")

    def shell(w, half_lantern, tuck):
        r.poly([(-half_lantern + 6, top), (half_lantern - 6, top), (half_lantern, dk + 3), (-half_lantern, dk + 3)],
               "$roof")
        h = fillet([(-w, ev - 3), (w, ev - 3), (w, -44), (w - tuck, sk), (-w + tuck, sk), (-w, -44)], 3, n=2)
        r.poly(h, "$body")
        r.poly(clip(h, box(-w - 3, ev - 3, w + 3, wb + 6)), "$cream", stroke="none")
        dark = shade_split(clip(h, box(-w - 3, wb + 6, w + 3, sk + 2)), (-w * 0.1, sk), (w, -44), least=6)[1]
        if dark:
            r.poly(dark, "$body.shade", stroke="none")
        roof = [(-w + 7, dk), (w - 7, dk), (w + 4, ev + 1), (-w - 4, ev + 1)]
        r.poly(roof, "$roof")

    shell(hl, lh, 7)
    for s in (1, -1):
        r.rect(min(s * P["d0"], s * P["d1"]), wt - 2, P["d1"] - P["d0"], sk - 2 - wt, "$dark", r=1, stroke="none")
        a, b = sorted((s * (hl - 5), s * (hl + 7)))
        r.rect(a, lamp_at(P)[1] - 7, b - a, 14, "$metal", r=1.5)
    r.rect(hl - 1, lamp_at(P)[1] - 5, 8, 10, "$cream", r=0.8, stroke="none")
    r.draw("front")
    shell(fw, fw - 13, 4)
    lx, ly = lamp_at(P, True)
    r.circle(lx, ly, 10, "$metal", stroke="none").circle(lx, ly, 7, "$cream", stroke="none")
    r.draw()
    part(r, J, "windows")

    def glass(fill):
        for x, w in panes(-P["d0"] + 7, P["d0"] - 7, P["n"], 7):
            r.rect(x, wt, w, wb - wt, fill, r=1.5, stroke="none")
        for s in (1, -1):
            a, b = sorted((s * (P["d1"] + 5), s * (hl - 5)))
            r.rect(a, wt, b - a, wb - wt, fill, r=1.2, stroke="none")

    def front(fill):
        for x, w in panes(-fw + 7, fw - 7, 2, 7):
            r.rect(x, wt, w, wb - wt, fill, r=1.5, stroke="none")

    both(r, "lit", glass)
    r.draw("front")
    front("$window")
    r.draw("lit@front")
    front("$lit")
    r.draw()
    for pid, s in (("door", 1), ("door_2", -1)):
        part(r, J, pid)
        x = min(s * P["d0"], s * P["d1"])
        w = P["d1"] - P["d0"]

        def leaf(fill, x=x, w=w):
            r.rect(x, wt - 2, w, sk - 2 - wt, "$wood", r=1, stroke="none")
            r.rect(x + 4.5, wt + 3, w - 9, 29, fill, r=1, stroke="none")

        both(r, "lit", leaf)
        r.draw("front").draw("lit@front").draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre")
        q = R * 0.36
        r.poly([(wx - q, wy - q), (wx + q, wy - q), (wx + q, wy + q), (wx - q, wy + q)], "$metal", stroke="none")
        r.draw("front").rect(s * (fw - 13) - 6, -2 * R, 12, 2 * R, "$tyre", r=2).draw()


def draw_professional(r, J, P):
    hl, sk, wb, wt, ev, dk, top, lh, fw, R = (P[k] for k in ("hl", "sk", "wb", "wt", "ev", "dk", "top", "lh", "fw", "R"))
    ax = P["ax"]
    part(r, J, "truck")
    r.rect(-hl - 7, sk - 6, 2 * hl + 14, 8, "$metal", r=1.5)
    r.poly(fillet([(-ax - 24, sk - 2), (ax + 24, sk - 2), (ax + 24, -R - 2), (ax + 8, -R + 5), (-ax - 8, -R + 5),
                   (-ax - 24, -R - 2)], 2, n=3), "$metal")
    for s in (1, -1):       # a step under each platform door
        r.rect(min(s * P["d0"], s * P["d1"]), sk + 1, P["d1"] - P["d0"], 6, "$metal", r=1)
    r.draw("front").rect(-fw - 1, sk - 5, 2 * fw + 2, 10, "$metal", r=2)
    r.rect(-6, sk - 3, 12, 6, "$metal.shade", r=1.5, stroke="none").draw()
    part(r, J, "pole")
    x0, y0 = J["pole"]
    tx, ty = P["tx"], P["ty"]
    r.poly([(x0 - 1, y0 - 3), (x0 + 1, y0 + 3), (tx + 0.6, ty + 7), (tx - 0.6, ty + 2.4)], "$metal")
    r.circle(tx, ty + 4.5, 4.5, "$metal")
    r.poly(fillet([(x0 - 15, top + 2), (x0 - 9, top - 5), (x0 + 9, top - 5), (x0 + 15, top + 2)], 2, n=3), "$metal")
    r.draw("front").poly([(-2.6, top), (2.6, top), (1.9, ty + 4), (-1.9, ty + 4)], "$metal")
    r.rect(-3, ty, 6, 9, "$metal", r=2)
    r.poly(fillet([(-13, top + 2), (-8, top - 5), (8, top - 5), (13, top + 2)], 2, n=3), "$metal").draw()
    part(r, J, "body")

    def shell(w, half_lantern, tuck, drop):
        r.poly(fillet([(-half_lantern, dk + 2), (-half_lantern + 5, top + 3.5), (half_lantern - 5, top + 3.5),
                       (half_lantern, dk + 2)], [0, 2, 2, 0], n=3), "$cream")
        r.poly(fillet([(-half_lantern - 2, top + 5), (-half_lantern + 6, top), (half_lantern - 6, top),
                       (half_lantern + 2, top + 5)], [1, 4, 4, 1], n=4), "$roof")
        h = fillet([(-w, ev - 2), (w, ev - 2), (w, -42), (w - tuck, sk), (-w + tuck, sk), (-w, -42)],
                   [1, 1, 14, 3, 3, 14], n=6)
        r.poly(h, "$body")
        r.poly(clip(h, box(-w - 3, ev - 2, w + 3, wb + 5)), "$cream")
        r.poly(clip(h, box(-w - 3, sk - 6, w + 3, sk + 2)), "$body.shade", stroke="none")
        r.poly(fillet([(-w - 3, ev + 1), (-w - 3, ev - 2), (-w + drop, dk), (w - drop, dk), (w + 3, ev - 2),
                       (w + 3, ev + 1)], [1, 3, 8, 8, 3, 1], n=5), "$roof")

    shell(hl, lh, 5, 14)
    for x, w in panes(-lh + 8, lh - 8, 10, 5):       # the lantern's small lights
        r.rect(x, top + 6.5, w, 4, "$dark", r=0.5, stroke="none")
    r.poly([(-hl + 14, dk + 2), (-hl * 0.3, dk + 2), (-hl * 0.32, dk + 6), (-hl + 9, dk + 6)], "$roof.light",
           stroke="none")
    r.rect(-P["d0"] + 5, -44, 2 * P["d0"] - 10, 4, "$cream", stroke="none")
    r.rect(-P["d0"] + 5, -30, 2 * P["d0"] - 10, 4, "$cream", stroke="none")
    for s in (1, -1):
        r.rect(min(s * P["d0"], s * P["d1"]), wt - 2, P["d1"] - P["d0"], sk - 1 - wt, "$dark", r=1, stroke="none")
        a, b = sorted((s * (hl - 3), s * (hl + 5)))
        r.rect(a, lamp_at(P)[1] - 5.5, b - a, 11, "$metal", r=2)
    r.rect(hl + 2, lamp_at(P)[1] - 5, 4, 10, "$cream", r=1.6)
    r.draw("front")
    shell(fw, fw - 13, 3, 9)
    for x, w in panes(-fw + 20, fw - 20, 3, 4):
        r.rect(x, top + 6.5, w, 4, "$dark", r=0.5, stroke="none")
    lx, ly = lamp_at(P, True)
    r.circle(lx, ly, 8.5, "$metal").circle(lx, ly, 6, "$cream")
    for s in (1, -1):
        r.rect(min(s * 14, s * (fw - 6)), -44, fw - 20, 4, "$cream", stroke="none")
    r.draw()
    part(r, J, "windows")

    def streak(x):
        r.poly([(x + 4, wt + 3), (x + 10, wt + 3), (x + 7, wb - 5), (x + 3, wb - 5)], "#ffffff", stroke="none",
               opacity=0.55)

    def glass(fill):
        for x, w in panes(-P["d0"] + 6, P["d0"] - 6, P["n"], 6):
            r.rect(x, wt, w, wb - wt, fill, r=2)
            streak(x)
        for s in (1, -1):
            a, b = sorted((s * (P["d1"] + 4), s * (hl - 4)))
            r.rect(a, wt, b - a, wb - wt, fill, r=1.5)

    def front(fill):
        xs = [(-fw + 5, 17), (-fw + 26, 2 * fw - 52), (fw - 22, 17)]
        for x, w in xs:
            r.rect(x, wt, w, wb - wt, fill, r=1.5)
        streak(xs[1][0])

    both(r, "lit", glass)
    r.draw("front")
    front("$window")
    r.draw("lit@front")
    front("$lit")
    r.draw()
    for pid, s in (("door", 1), ("door_2", -1)):
        part(r, J, pid)
        x = min(s * P["d0"], s * P["d1"])
        w = P["d1"] - P["d0"]

        def leaf(fill, x=x, w=w):
            r.rect(x, wt - 2, w, sk - 1 - wt, "$wood", r=1)
            for px in (x + 3, x + w / 2 + 1.2):
                r.rect(px, wt + 1.5, w / 2 - 4.2, 32, fill, r=1)
                r.rect(px, wt + 39, w / 2 - 4.2, sk - 10 - wt - 36, "$wood.shade", r=0.6, stroke="none")

        both(r, "lit", leaf)
        r.draw("front").draw("lit@front").draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.66, "$metal")
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            r.circle(wx + dx * R * 0.4, wy + dy * R * 0.4, 2.0, "$tyre", stroke="none")
        r.draw("front").rect(s * (fw - 12) - 4.5, -2 * R, 9, 2 * R, "$tyre", r=2).draw()


COLOURS = {
    "rounded": {"body": "#e8443a", "cream": "#fff3dc", "roof": "#9aa3ad", "window": "#bfe3ff", "lit": "#ffe27a",
                "wood": "#c98a4b", "metal": "#b8c4d2", "tyre": "#575d68", "dark": "#4a4f5a",
                "line": "#5a1410"},
    "simple": {"body": "#e8443a", "cream": "#fff3dc", "roof": "#9aa3ad", "window": "#bfe3ff", "lit": "#ffe27a",
               "wood": "#c98a4b", "metal": "#b8c4d2", "tyre": "#575d68", "dark": "#4a4f5a",
               "line": "#891710"},
    "professional": {"body": "#c94a3f", "cream": "#f8efdc", "roof": "#9b9ea3", "window": "#b9d6ee", "lit": "#f6d98a",
                     "wood": "#b07a4c", "metal": "#8b9098", "tyre": "#555a63", "dark": "#4a4f5a",
                     "line": "#501d19"},
}
VARIANTS = {
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8f6d14"),
               "professional": ("#e2b843", "#5a4518")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": (16, "#ffe27a"), "simple": (14, "#ffe27a"), "professional": (11, "#f6d98a")}


def build(style: str) -> Rig:
    """One style of the tram car: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tram car", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.view("front", {pid: {"swap": "front"} for pid in SKELETON})
    doors = ("door", "door_2")
    for name, fold, look in (("closed", 1, "plain"), ("open", FOLD, "plain"), ("on", 1, "lit")):
        r.state(name, {**{d: {"scale_x": fold, "swap": look} for d in doors}, "windows": {"swap": look}})
        r.state(f"{name}@front", {**{d: {"scale_x": 1, "swap": "lit@front" if name == "on" else "front"} for d in doors},
                                  "windows": {"swap": "lit@front" if name == "on" else "front"}})
    rad, colour = GLOW[style]
    r.glow(lamp_at(P), rad, colour, states=("on",), rays=0, parent="body")
    r.glow(lamp_at(P, True), rad * 0.8, colour, states=("on",), rays=0, view="front")
    r.data["views"]["front"]["glow"]["z"] = 4       # the front lamp sits on the dash: its halo lies over it
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} heritage tram car: a short red car with a cream window band, a "
                             "grey roof with a raised lantern, wooden doors on both end platforms, a trolley pole "
                             "trailing back and two axles; side view facing right, front view; colour variants "
                             f"{', '.join(VARIANTS)}. States closed / open (the doors fold), on (headlamp and "
                             "windows lit). Drives with rolling wheels; the pole turns about its roof base.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "tram_car"),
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
        sheet.save(os.path.join(a.out, f"tram_car-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
