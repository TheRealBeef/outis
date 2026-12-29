#!/usr/bin/env python3
"""railway_car (a passenger coach that a locomotive pulls) in every style (rounded, simple, professional) from
one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: coach body, arched roof with a raised clerestory, underframe) + windows (the side
  windows, redrawn lit in the state on) + door / door_2 (the hinged end doors, front and rear, each pivoting on
  its outer edge) + coupler_1 / coupler_2 (rear and front, joints at the hook: where the next car hooks on) +
  bogie_1 / bogie_2 + wheel_1 .. wheel_4 (joints at the axles, so the drive clip rolls them);
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states closed / open / on + colours.

    python scripts/dev/assets/items/railway_car.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/railway_car.py --style simple --save

Told from ``train`` and ``tram``: no cab, no nose, no lamps; both ends alike with a coupler, an arched roof with a
clerestory. Rig coords: y down, ground (rail top) at y 0, x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="railway_car", name="railway car", emoji="1F683", group="travel_places",
            subgroup="transport-ground",
            tags=["railway car", "railway carriage", "passenger car", "coach", "wagon", "train", "rail", "railway",
                  "transport", "vehicle"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 400, "w": 1250, "d": 290}, drawn="side",
            main="body", tier=2, aliases=["railway carriage", "passenger car", "train carriage", "rail coach"])

SKELETON = {
    "body": (None, 0, "body"),
    "coupler_1": ("body", -2, None), "coupler_2": ("body", -2, None),
    "bogie_1": ("body", -1, None), "bogie_2": ("body", -1, None),
    "wheel_1": ("body", 2, "wheel_1"), "wheel_2": ("body", 2, "wheel_2"),
    "wheel_3": ("body", 2, "wheel_3"), "wheel_4": ("body", 2, "wheel_4"),
    "windows": ("body", 1, None),
    "door": ("body", 3, "door"), "door_2": ("body", 3, None),
}

# hl = body half length, B = body bottom, E = eaves, T = roof top, C = clerestory top, cl = clerestory half length,
# wt / wb = window top / bottom, band = cream band top / bottom, n = side windows, gap = between them, do / dw = door
# outer edge's distance from the body end / width, R = wheel radius, bc = bogie centre |x|, ws = half wheel spacing,
# cy / cx = coupler height / reach past the body end, hw = front half width, gx = front wheel |x|
PROPS = {
    "rounded": {"hl": 184, "B": -32, "E": -112, "T": -128, "C": -142, "cl": 128, "wt": -100, "wb": -72,
                "band": (-112, -64), "n": 5, "gap": 14, "do": 15, "dw": 34, "R": 17, "bc": 112, "ws": 23,
                "cy": -36, "cx": 20, "hw": 49, "gx": 27},
    "simple": {"hl": 190, "B": -28, "E": -110, "T": -126, "C": -139, "cl": 136, "wt": -100, "wb": -72,
               "band": (-110, -64), "n": 6, "gap": 12, "do": 13, "dw": 30, "R": 14, "bc": 118, "ws": 22,
               "cy": -32, "cx": 18, "hw": 48, "gx": 26},
    "professional": {"hl": 200, "B": -25, "E": -110, "T": -124, "C": -135, "cl": 158, "wt": -101, "wb": -73,
                     "band": (-106, -66), "n": 8, "gap": 9, "do": 9, "dw": 25, "R": 12, "bc": 130, "ws": 22,
                     "cy": -30, "cx": 14, "hw": 47, "gx": 24},
}
OPEN = 0.18


def joints(P):
    hl, bc, ws, R = P["hl"], P["bc"], P["ws"], P["R"]
    dy = (P["wt"] + P["B"]) / 2
    return {"body": (0.0, 0.0), "windows": (0.0, (P["wt"] + P["wb"]) / 2),
            "coupler_1": (-hl - P["cx"], P["cy"]), "coupler_2": (hl + P["cx"], P["cy"]),
            "bogie_1": (-bc, -R), "bogie_2": (bc, -R),
            "wheel_1": (-bc - ws, -R), "wheel_2": (-bc + ws, -R),
            "wheel_3": (bc - ws, -R), "wheel_4": (bc + ws, -R),
            "door": (hl - P["do"], dy), "door_2": (-hl + P["do"], dy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def window_spans(P):
    """The side windows (x, w) between the two end doors."""
    x1 = P["hl"] - P["do"] - P["dw"] - P["gap"]
    w = (2 * x1 - P["gap"] * (P["n"] - 1)) / P["n"]
    return [(-x1 + i * (w + P["gap"]), w) for i in range(P["n"])]


def door_x(P, pid):
    """Left edge of a door leaf."""
    return P["hl"] - P["do"] - P["dw"] if pid == "door" else -P["hl"] + P["do"]


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def front_windows(P, half):
    """End windows (x, w) either side of the gangway, whose frame reaches ``half`` from the centre."""
    a, b = half + 4, P["hw"] - 7
    return [(-b, b - a), (a, b - a)]


def draw_rounded(r, J, P):
    hl, B, E, T, C, R, hw = P["hl"], P["B"], P["E"], P["T"], P["C"], P["R"], P["hw"]
    wt, wb = P["wt"], P["wb"]
    b0, b1 = P["band"]
    for k, s in ((1, -1), (2, 1)):
        part(r, J, f"coupler_{k}")
        x, y = J[f"coupler_{k}"]
        r.capsule([x - s * 2, y], [s * (hl - 10), y], 7, 7, "$bogie")
        r.draw("front").draw()
        part(r, J, f"bogie_{k}")
        bx = s * P["bc"]
        r.rrect(bx - P["ws"] - 16, B - 8, 2 * P["ws"] + 32, 24, 11, "$bogie")
        r.draw("front").draw()
    part(r, J, "body")
    hull = soft([[-hl, B], [-hl, E - 6], [hl, E - 6], [hl, B]], [15, 10, 10, 15], count=90)
    r.poly(hull, "$body", smooth=True)
    r.rrect(-P["cl"], C, 2 * P["cl"], T - C + 14, 11, "$roof")
    r.poly(soft([[-hl - 7, E + 4], [-hl + 5, T], [hl - 5, T], [hl + 7, E + 4]], [7, 14, 14, 7], count=90), "$roof",
           smooth=True)
    r.poly(clip(hull, box(-hl - 2, E + 4, hl + 2, b1)), "$band", stroke="none")
    r.poly(clip(hull, box(-hl - 2, B - 11, hl + 2, B + 2)), "$body.shade", stroke="none")
    for pid in ("door", "door_2"):
        r.rrect(door_x(P, pid) + 1, wt - 3, P["dw"] - 2, B - 7 - wt + 3, 6, "$inside", stroke="none")
    r.draw("front")
    r.rrect(-hw + 7, B - 8, 2 * hw - 14, 20, 8, "$bogie")
    fh = soft([[-hw, B], [-hw, E - 6], [hw, E - 6], [hw, B]], [14, 8, 8, 14], count=60)
    r.poly(fh, "$body", smooth=True)
    r.rrect(-21, C, 42, T - C + 18, 10, "$roof")
    r.poly(soft([[-hw - 5, E + 5], [-hw + 6, E - 8], [-20, T], [20, T], [hw - 6, E - 8], [hw + 5, E + 5]],
                [6, 14, 14, 14, 14, 6], count=70), "$roof", smooth=True)
    r.poly(clip(fh, box(-hw - 2, E + 5, hw + 2, b1)), "$band", stroke="none")
    r.poly(clip(fh, box(-hw - 2, B - 11, hw + 2, B + 2)), "$body.shade", stroke="none")
    r.rrect(-19, wt - 4, 38, B - 4 - wt + 4, 8, "$bogie", stroke="none")
    r.rrect(-12, wt + 3, 24, B - 6 - wt - 3, 6, "$body", stroke="none")
    r.rrect(-9.5, -36, 19, 13, 6, "$roof", stroke="none")
    r.draw()
    part(r, J, "windows")
    for name, fill in ((None, "$window"), ("on", "$lamp")):
        if name:
            r.draw(name)
        for x, w in window_spans(P):
            r.rrect(x, wt, w, wb - wt, 9, fill, stroke="none")
        r.draw("on@front" if name else "front")
        for x, w in front_windows(P, 18):
            r.rrect(x, wt, w, wb - wt, 6, fill, stroke="none")
        r.rrect(-7, wt + 8, 14, 20, 5, fill, stroke="none")
        r.draw()
    for pid in ("door", "door_2"):
        part(r, J, pid)
        x = door_x(P, pid)
        for name, fill in ((None, "$window"), ("on", "$lamp")):
            if name:
                r.draw(name)
            r.rrect(x, wt - 4, P["dw"], B - 6 - wt + 4, 7, "$body.shade", stroke="none")
            r.rrect(x + 7, wt + 3, P["dw"] - 14, wb - wt - 3, 6, fill, stroke="none")
            r.draw()
        r.draw("front").draw("on@front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        tri = [[wx + R * 0.72 * math.sin(math.radians(a)), wy - R * 0.72 * math.cos(math.radians(a))]
               for a in (0, 120, 240)]
        r.poly(soft(tri, 4, count=18), "$roof", smooth=True, stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * P["gx"] - 8, -24, 16, 24, 6, "$tyre")
        r.draw()


def draw_simple(r, J, P):
    hl, B, E, T, C, R, hw = P["hl"], P["B"], P["E"], P["T"], P["C"], P["R"], P["hw"]
    wt, wb = P["wt"], P["wb"]
    b1 = P["band"][1]
    for k, s in ((1, -1), (2, 1)):
        part(r, J, f"coupler_{k}")
        x, y = J[f"coupler_{k}"]
        xs = sorted((x, s * (hl - 8)))
        r.rect(xs[0], y - 5, xs[1] - xs[0], 10, "$bogie", r=1.5)
        r.draw("front").draw()
        part(r, J, f"bogie_{k}")
        bx, w = s * P["bc"], P["ws"] + 15
        r.poly(fillet([[bx - w, B - 5], [bx + w, B - 5], [bx + w - 9, -9], [bx - w + 9, -9]], 2), "$bogie")
        r.draw("front").draw()
    part(r, J, "body")
    r.poly(fillet([[-48, B - 4], [48, B - 4], [40, -13], [-40, -13]], 2), "$bogie")
    hull = box(-hl, E - 2, hl, B)
    r.poly(fillet(hull, [2, 2, 4, 4]), "$body")
    r.poly(fillet([[-P["cl"], T + 4], [-P["cl"] + 6, C], [P["cl"] - 6, C], [P["cl"], T + 4]], 2), "$roof")
    r.poly(fillet([[-hl - 6, E + 3], [-hl - 2, E - 6], [-hl + 14, T], [hl - 14, T], [hl + 2, E - 6], [hl + 6, E + 3]],
                  2), "$roof")
    dark = shade_split(box(-hl + 1, b1, hl - 1, B - 1), [-hl * 0.35, B], [hl, b1 + 15], least=6)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly(box(-hl, E + 3, hl, b1), "$band", stroke="none")
    for pid in ("door", "door_2"):
        r.rect(door_x(P, pid) + 1, wt - 2, P["dw"] - 2, B - 5 - wt, "$inside", r=1.5, stroke="none")
    r.draw("front")
    r.poly(fillet([[-hw + 6, B - 4], [hw - 6, B - 4], [hw - 12, -10], [-hw + 12, -10]], 2), "$bogie")
    r.poly(fillet(box(-hw, E - 2, hw, B), [2, 2, 4, 4]), "$body")
    r.poly(fillet([[-22, T + 4], [-18, C], [18, C], [22, T + 4]], 2), "$roof")
    r.poly(fillet([[-hw - 5, E + 3], [-hw, E - 7], [-24, T], [24, T], [hw, E - 7], [hw + 5, E + 3]], 2), "$roof")
    dark = shade_split(box(-hw + 1, b1, hw - 1, B - 1), [-hw * 0.2, B], [hw, b1 - 2], least=6)[1]
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.poly(box(-hw, E + 3, hw, b1), "$band", stroke="none")
    r.rect(-18, wt - 3, 36, B - wt + 3, "$bogie", r=2, stroke="none")
    r.rect(-11.5, wt + 4, 23, B - 4 - wt, "$body", r=2, stroke="none")
    r.poly(box(-8, -41, 8, -29), "$roof", stroke="none")
    r.draw()
    part(r, J, "windows")
    for name, fill in ((None, "$window"), ("on", "$lamp")):
        if name:
            r.draw(name)
        for x, w in window_spans(P):
            r.rect(x, wt, w, wb - wt, fill, r=2, stroke="none")
        r.draw("on@front" if name else "front")
        for x, w in front_windows(P, 18):
            r.rect(x, wt, w, wb - wt, fill, r=2, stroke="none")
        r.rect(-7, wt + 9, 14, 18, fill, r=1.5, stroke="none")
        r.draw()
    for pid in ("door", "door_2"):
        part(r, J, pid)
        x = door_x(P, pid)
        for name, fill in ((None, "$window"), ("on", "$lamp")):
            if name:
                r.draw(name)
            r.rect(x, wt - 3, P["dw"], B - 3 - wt, "$body.shade", r=1.5, stroke="none")
            r.rect(x + 6, wt + 3, P["dw"] - 12, wb - wt - 3, fill, r=1.5, stroke="none")
            r.draw()
        r.draw("front").draw("on@front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        q = R * 0.62
        r.poly([[wx, wy - q], [wx + q, wy], [wx, wy + q], [wx - q, wy]], "$roof", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rect((-1 if k == 1 else 1) * P["gx"] - 7, -20, 14, 20, "$tyre", r=2)
        r.draw()


def draw_professional(r, J, P):
    hl, B, E, T, C, R, hw = P["hl"], P["B"], P["E"], P["T"], P["C"], P["R"], P["hw"]
    wt, wb = P["wt"], P["wb"]
    b0, b1 = P["band"]
    for k, s in ((1, -1), (2, 1)):
        part(r, J, f"coupler_{k}")
        x, y = J[f"coupler_{k}"]
        r.poly(fillet([[s * (hl - 6), y - 3], [x - s * 7, y - 3], [x - s * 7, y - 5.5], [x, y - 5.5], [x, y + 5.5],
                       [x - s * 7, y + 5.5], [x - s * 7, y + 3], [s * (hl - 6), y + 3]], 1), "$bogie")
        r.draw("front").draw()
        part(r, J, f"bogie_{k}")
        bx, w = s * P["bc"], P["ws"] + 14
        r.poly(fillet([[bx - w, -15], [bx - w + 5, -21], [bx - 12, -21], [bx - 9, B - 4], [bx + 9, B - 4],
                       [bx + 12, -21], [bx + w - 5, -21], [bx + w, -15], [bx + w - 3, -9], [bx + 13, -9], [bx + 9, -5],
                       [bx - 9, -5], [bx - 13, -9], [bx - w + 3, -9]], 1.5), "$bogie")
        r.rrect(bx - 7, -17, 14, 8, 1.5, "$bogie.shade", stroke="none")
        r.draw("front").draw()
    part(r, J, "body")
    r.rrect(-66, B - 4, 58, 17, 2, "$bogie")
    r.rrect(2, B - 4, 44, 14, 2, "$bogie")
    r.poly(fillet(box(-hl, E - 2, hl, B), [2, 2, 3, 3]), "$body")
    r.poly(fillet([[-P["cl"] - 8, T + 3], [-P["cl"], C], [P["cl"], C], [P["cl"] + 8, T + 3]], [0, 5, 5, 0], n=3),
           "$roof")
    r.poly(fillet([[-hl - 5, E + 2], [-hl - 3, E - 5], [-hl + 14, T], [hl - 14, T], [hl + 3, E - 5], [hl + 5, E + 2]],
                  [1, 4, 12, 12, 4, 1], n=5), "$roof")
    r.rrect(-hl + 26, T + 3, hl * 1.25, 3.6, 1.8, "$roof.light", stroke="none")
    r.rect(-hl, b0, 2 * hl, b1 - b0, "$band")
    r.rect(-hl + 1, B - 10, 2 * hl - 2, 9, "$body.shade", stroke="none")
    r.rrect(-hl + P["do"] + P["dw"] + 8, b1 + 6, hl * 0.9, 4, 2, "$body.light", stroke="none")
    for pid in ("door", "door_2"):
        r.rrect(door_x(P, pid), wt - 3, P["dw"], B - 2 - wt, 2, "$inside", stroke="none")
    r.draw("front")
    r.rrect(-hw + 7, B - 5, 2 * hw - 14, 16, 2, "$bogie")
    fh = box(-hw, E - 2, hw, B)
    r.poly(fillet(fh, [2, 2, 3, 3]), "$body")
    r.poly(fillet([[-26, T + 3], [-21, C], [21, C], [26, T + 3]], [0, 4, 4, 0], n=3), "$roof")
    r.poly(spline([[-hw - 4, E + 2], [-hw - 1, E - 5], [-hw * 0.6, T + 2], [0, T], [hw * 0.6, T + 2], [hw + 1, E - 5],
                   [hw + 4, E + 2]], per=6, closed=False), "$roof")
    r.rrect(-hw * 0.6, T + 4, 30, 3.4, 1.7, "$roof.light", stroke="none")
    r.rect(-hw, b0, 2 * hw, b1 - b0, "$band")
    r.rect(-hw + 1, B - 10, 2 * hw - 2, 9, "$body.shade", stroke="none")
    r.rrect(-19, wt - 4, 38, B + 2 - wt, 3, "$bogie")
    r.rrect(-13, wt + 2, 26, B - 5 - wt, 1.5, "$body")
    for s in (-1, 1):
        r.circle(s * (hw - 13), -33, 6, "$bogie")
    r.rrect(-7, -34, 14, 10, 2, "$bogie")
    r.draw()
    part(r, J, "windows")
    for name, fill in ((None, "$window"), ("on", "$lamp")):
        if name:
            r.draw(name)
        for x, w in window_spans(P):
            r.rrect(x, wt, w, wb - wt, 2.5, fill)
            r.poly([[x + 7, wt + 3], [x + 13, wt + 3], [x + 8, wb - 4], [x + 2.5, wb - 4]], "#ffffff", stroke="none",
                   opacity=0.55)
        r.draw("on@front" if name else "front")
        for x, w in front_windows(P, 18):
            r.rrect(x, wt, w, wb - wt, 2.5, fill)
        r.rrect(-8, wt + 7, 16, 22, 2, fill)
        r.draw()
    for pid in ("door", "door_2"):
        part(r, J, pid)
        x, s = door_x(P, pid), 1 if pid == "door" else -1
        for name, fill in ((None, "$window"), ("on", "$lamp")):
            if name:
                r.draw(name)
            r.rrect(x, wt - 3, P["dw"], B - 2 - wt, 2, "$body")
            r.rrect(x + 4.5, wt + 2, P["dw"] - 9, wb - wt - 2, 2, fill)
            hx = x + P["dw"] / 2 - s * (P["dw"] / 2 - 5)
            r.rrect(hx - 2.5, wb + 6, 5, 11, 2.4, "$roof", stroke="none")
            r.draw()
        r.draw("front").draw("on@front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.6, "$roof")
        for a in (45, 135):
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            r.capsule([wx - c * R * 0.4, wy - s * R * 0.4], [wx + c * R * 0.4, wy + s * R * 0.4], 2.6, 2.6, "$bogie",
                      stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * P["gx"] - 5.5, -17, 11, 17, 2, "$tyre")
        r.draw()


COLOURS = {
    "rounded": {"body": "#5cc46a", "band": "#fff3dc", "roof": "#9aa3ad", "window": "#bfe3ff", "inside": "#4a4f5a",
                "bogie": "#6b7380", "tyre": "#575d68", "lamp": "#ffd23f", "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "band": "#fff3dc", "roof": "#9aa3ad", "window": "#bfe3ff", "inside": "#4a4f5a",
               "bogie": "#6b7380", "tyre": "#575d68", "lamp": "#ffd23f", "line": "#2e7a38"},
    "professional": {"body": "#4e9a58", "band": "#f8efdc", "roof": "#9b9ea3", "window": "#b9d6ee",
                     "inside": "#4a4f57", "bogie": "#6b7380", "tyre": "#555a63", "lamp": "#f2c94c",
                     "line": "#1f3e23"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "brown": {"rounded": ("#c98a4b", "#5a3a18"), "simple": ("#c98a4b", "#7a4c20"),
              "professional": ("#975f3c", "#44291a")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy coach with a puffy grey roof, five round-cornered windows and fat wheels",
        "simple": "a crisp cut-card coach with a faceted roof, six square windows and one straight shade cut",
        "professional": "a coach with a long clerestory roof, eight windows, colour edges, sprung bogies, underfloor "
                        "boxes and gloss streaks"}


def build(style: str) -> Rig:
    """One style of the coach: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    r = Rig("Railway car", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    r.view("side", {})
    r.view("front", {pid: {"swap": "front"} for pid in SKELETON})
    doors = ("door", "door_2")
    for name, fold, look in (("closed", 1, "plain"), ("open", OPEN, "plain"), ("on", 1, "on")):
        r.state(name, {"windows": {"swap": look}, **{d: {"scale_x": fold, "swap": look} for d in doors}})
        r.state(f"{name}@front", {"windows": {"swap": "on@front" if look == "on" else "front"},
                                  **{d: {"scale_x": 1, "swap": "front"} for d in doors}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} green railway car (a passenger coach without an engine): "
                             f"{LOOK[style]}; side view facing right, both ends alike: a cream band round the windows, "
                             "a door near each end, a coupler at each end (parts coupler_1 rear, coupler_2 front: hook "
                             "it behind a locomotive or another car there), two bogies with two wheels each; front "
                             "view of the end wall (gangway door between two windows); rolls with spinning wheels "
                             "(drive); states closed / open (both doors swung out, the dark doorways showing) / on "
                             f"(windows lit warm yellow, doors closed); colour variants {', '.join(VARIANTS)}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "railway_car"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"railway_car-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
