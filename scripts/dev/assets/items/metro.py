#!/usr/bin/env python3
"""metro (an underground / subway car) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: car body, window band, cab end, both dark doorways) + bogie_1 / bogie_2 (frames behind
  the wheels) + wheel_1 .. wheel_4 (rear to front, each joint at its axle) + door .. door_4 (the leaves of the two
  double doors, rear to front);
- ``PROPS``: proportions per style (length, roof, cab end, window band, doorways, wheels, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views (side, front) + states off / on (headlamps glow) /
  open (the leaves of both doors slide apart).

    python scripts/dev/assets/items/metro.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/metro.py --style simple --save

Drawn side, facing right: a long low car with a flat raked cab end, no pantograph (third rail). The front view is
the tunnel-shaped cab end: arched roof, three-part windscreen round the middle emergency door, destination strip.
Rig coords: y down, ground (rail top) at y 0, x 0 under the centre; light top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, fillet, in_px, shade_split, soft  # noqa: E402

META = dict(id="metro", name="metro", emoji="1F687", group="travel_places", subgroup="transport-ground",
            tags=["metro", "subway", "underground", "tube", "rapid transit", "train", "rail", "transport", "vehicle",
                  "city"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 365, "w": 1150, "d": 270}, drawn="side",
            main="body", tier=2, aliases=["subway", "underground", "subway train", "tube train"])

DOORS = ("door", "door_2", "door_3", "door_4")
SKELETON = {"body": (None, 0, "body"), "bogie_1": ("body", -3, None), "bogie_2": ("body", -3, None),
            "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "wheel_3": ("body", -1, "wheel_3"), "wheel_4": ("body", -1, "wheel_4"),
            "door": ("body", 1, "door"), "door_2": ("body", 1, None), "door_3": ("body", 1, None),
            "door_4": ("body", 1, None)}

# rig px: hl = half length, T / B = roof / body bottom, rake = how far the cab end leans back at the roof, cab =
# where the red cab end starts, wt / wb = window band top / bottom, m = band rim round the panes, sk = blue skirt
# top, doors = doorway centres, dw = one leaf's width, dt = doorway top, R = wheel radius, bc = bogie centre |x|,
# ws = half wheel spacing, hw = front-view half width, gx = front-view wheel |x|
PROPS = {
    "rounded": {"hl": 192, "T": -128, "B": -28, "rake": 22, "cab": 142, "wt": -104, "wb": -66, "m": 6, "sk": -43,
                "doors": (-92, 52), "dw": 25, "dt": -110, "R": 17, "bc": 128, "ws": 23, "hw": 48, "gx": 27},
    "simple": {"hl": 196, "T": -128, "B": -21, "rake": 24, "cab": 146, "wt": -104, "wb": -66, "m": 5, "sk": -35,
               "doors": (-92, 54), "dw": 24, "dt": -110, "R": 14, "bc": 132, "ws": 22, "hw": 47, "gx": 26},
    "professional": {"hl": 202, "T": -128, "B": -20, "rake": 20, "cab": 156, "wt": -102, "wb": -66, "m": 3.5,
                     "sk": -32, "doors": (-92, 58), "dw": 22, "dt": -108, "R": 12.5, "bc": 138, "ws": 22, "hw": 47,
                     "gx": 25},
}
OPEN_SLIDE = 0.86


def joints(P):
    bc, ws, R = P["bc"], P["ws"], P["R"]
    J = {"body": (0.0, 0.0), "bogie_1": (-bc, -R), "bogie_2": (bc, -R), "wheel_1": (-bc - ws, -R),
         "wheel_2": (-bc + ws, -R), "wheel_3": (bc - ws, -R), "wheel_4": (bc + ws, -R)}
    for k, pid in enumerate(DOORS):
        J[pid] = (P["doors"][k // 2] + (-0.5 if k % 2 == 0 else 0.5) * P["dw"], (P["dt"] + P["B"]) / 2)
    return J


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def side_corners(P):
    """Side outline: flat rear wall, long roof, raked cab end, a short upright bumper line."""
    hl, T, B, rake = P["hl"], P["T"], P["B"], P["rake"]
    return [[-hl, B], [-hl, T], [hl - rake, T], [hl, -58], [hl, B]]


def nose_x(P, y):
    """x of the cab end at height y."""
    t = max(0.0, min(1.0, (y - P["T"]) / (-58 - P["T"])))
    return P["hl"] - P["rake"] * (1 - t)


def panes(P, gap):
    """Side window spans inside the band: behind the rear door, between the doors (two), before the cab."""
    a, b = P["doors"]
    dw, m = P["dw"], P["m"]
    spans = [(-P["hl"] + 12 + m, a - dw - m, 1), (a + dw + m, b - dw - m, 2), (b + dw + m, P["cab"] - m, 1)]
    out = []
    for x0, x1, n in spans:
        w = (x1 - x0 - gap * (n - 1)) / n
        out += [(round(x0 + i * (w + gap), 1), round(x0 + i * (w + gap) + w, 1)) for i in range(n)]
    return out


def cab_pane(P, inset):
    """The windscreen seen from the side, its front edge following the rake."""
    t, b, x0 = P["wt"] + P["m"], P["wb"] - P["m"], P["cab"] + P["m"] + 2
    return [[x0, t], [nose_x(P, t) - inset, t], [nose_x(P, b) - inset, b], [x0, b]]


def cut(r, hull, pts, fill, **kw):
    piece = clip(hull, pts)
    if piece:
        r.poly(piece, fill, **kw)


def draw_rounded(r, J, P):
    hl, T, B, R, wt, wb, m, hw = (P[k] for k in ("hl", "T", "B", "R", "wt", "wb", "m", "hw"))
    dw, dt, sk = P["dw"], P["dt"], P["sk"]
    for k in (1, 2):
        bx, by = J[f"bogie_{k}"]
        part(r, J, f"bogie_{k}").rrect(bx - P["ws"] - 6, by - 10, 2 * P["ws"] + 12, 18, 8, "$bogie")
        r.draw("front")
        if k == 1:
            r.rrect(-hw + 6, by - 12, 2 * hw - 12, 20, 8, "$bogie")
        r.draw()
    part(r, J, "body")
    hull = soft(side_corners(P), [14, 26, 34, 26, 14], count=90)
    r.poly(hull, "$body", smooth=True)
    cut(r, hull, box(P["cab"], T - 2, hl + 2, B + 2), "$red", stroke="none")
    cut(r, hull, box(-hl - 2, sk, hl + 2, B + 2), "$blue", stroke="none")
    r.poly(soft([[-hl + 12, wt], [nose_x(P, wt) - 5, wt], [nose_x(P, wb) - 6, wb], [-hl + 12, wb]],
                [12, 12, 10, 12], count=70), "$dark", smooth=True, stroke="none")
    for a, b in panes(P, 7):
        r.rrect(a, wt + m, b - a, wb - wt - 2 * m, 8, "$window", stroke="none")
    r.poly(soft(cab_pane(P, 12), [7, 7, 7, 7], count=30), "$window", smooth=True, stroke="none")
    for x in P["doors"]:
        r.rrect(x - dw - 1, dt, 2 * dw + 2, B - 5 - dt, 6, "$dark", stroke="none")
        r.rrect(x - 16, dt + 5, 10, B - 15 - dt, 5, "$yellow", stroke="none")
    r.ellipse(hl - 11, -54, 6, 7, "$lamp", stroke="none")
    r.draw("front")
    fh = soft([[-hw, B], [-hw, T], [hw, T], [hw, B]], [14, 40, 40, 14], count=72)
    r.poly(fh, "$body", smooth=True)
    face = soft([[-hw + 9, B], [-hw + 9, T + 10], [hw - 9, T + 10], [hw - 9, B]], [2, 32, 32, 2], count=60)
    r.poly(clip(face, box(-hw, T, hw, sk)), "$red", stroke="none")
    cut(r, fh, box(-hw - 2, sk, hw + 2, B + 2), "$blue", stroke="none")
    r.rrect(-20, T + 13, 40, 9, 4.5, "$yellow", stroke="none")
    r.rrect(-hw + 13, wt, 2 * hw - 26, wb - wt + 2, 12, "$dark", stroke="none")
    for x, w in ((-hw + 18, 18), (-9, 18), (hw - 36, 18)):
        r.rrect(x, wt + 5, w, wb - wt - 8, 6, "$window", stroke="none")
    for s in (-1, 1):
        r.circle(s * (hw - 19), -54, 6.5, "$lamp", stroke="none")
    r.rrect(-9, -41, 18, 11, 5, "$dark", stroke="none")
    r.draw()
    for k, pid in enumerate(DOORS):
        x = J[pid][0] - dw / 2 + 0.75
        part(r, J, pid).rrect(x, dt, dw - 1.5, B - 5 - dt, 5, "$red", stroke="none")
        r.rrect(x + 5, wt + 3, dw - 11.5, 34, 5, "$window", stroke="none")
        r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        tri = [[wx + R * 0.7 * math.cos(math.radians(a)), wy + R * 0.7 * math.sin(math.radians(a))]
               for a in (90, 210, 330)]
        r.poly(soft(tri, 4, count=18), "$body", smooth=True, stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rrect((-1 if k == 1 else 1) * P["gx"] - 7, -18, 14, 18, 5, "$tyre")
        r.draw()


def draw_simple(r, J, P):
    hl, T, B, R, wt, wb, m, hw = (P[k] for k in ("hl", "T", "B", "R", "wt", "wb", "m", "hw"))
    dw, dt, sk = P["dw"], P["dt"], P["sk"]
    for k in (1, 2):
        bx, by = J[f"bogie_{k}"]
        part(r, J, f"bogie_{k}").rect(bx - P["ws"] - 6, by - 9, 2 * P["ws"] + 12, 15, "$bogie", r=2)
        r.draw("front")
        if k == 1:
            r.rect(-hw + 6, by - 10, 2 * hw - 12, 16, "$bogie", r=2)
        r.draw()
    part(r, J, "body")
    hull = fillet([[-hl, B], [-hl, T + 10], [-hl + 10, T], [hl - P["rake"] - 14, T], [hl - P["rake"] + 6, T + 14],
                   [hl, -58], [hl, B]], [3, 3, 3, 4, 4, 4, 3])
    r.poly(hull, "$body")
    red = clip(hull, box(P["cab"], T - 2, hl + 2, sk))
    r.poly(red, "$red", stroke="none")
    blue = clip(hull, box(-hl - 2, sk, hl + 2, B + 2))
    r.poly(blue, "$blue", stroke="none")
    a, b = [0, B + 1], [hl + 1, -62]
    for piece, fill in ((clip(hull, box(-hl, T, P["cab"], sk)), "$body.shade"), (red, "$red.shade"),
                        (blue, "$blue.shade")):
        dark = shade_split(piece, a, b, least=6)[1]
        if dark:
            r.poly(dark, fill, stroke="none")
    r.poly([[-hl + 10, wt], [nose_x(P, wt) - 4, wt], [nose_x(P, wb) - 5, wb], [-hl + 10, wb]], "$dark",
           stroke="none")
    for x0, x1 in panes(P, 6):
        r.rect(x0, wt + m, x1 - x0, wb - wt - 2 * m, "$window", r=2, stroke="none")
    r.poly(cab_pane(P, 10), "$window", stroke="none")
    for x in P["doors"]:
        r.rect(x - dw - 1, dt, 2 * dw + 2, B - 4 - dt, "$dark", r=2, stroke="none")
        r.rect(x - 15, dt + 3, 10, B - 10 - dt, "$yellow", stroke="none")
    r.rect(hl - 16, -54, 12, 10, "$lamp", r=1, stroke="none")
    r.draw("front")
    fh = fillet([[-hw, B], [-hw, T + 34], [-hw + 9, T + 13], [-hw + 28, T], [hw - 28, T], [hw - 9, T + 13],
                 [hw, T + 34], [hw, B]], [3, 4, 4, 4, 4, 4, 4, 3])
    r.poly(fh, "$body")
    face = [[-hw + 8, sk], [-hw + 8, T + 37], [-hw + 16, T + 19], [-hw + 32, T + 8], [hw - 32, T + 8],
            [hw - 16, T + 19], [hw - 8, T + 37], [hw - 8, sk]]
    r.poly(face, "$red", stroke="none")
    blue = clip(fh, box(-hw - 2, sk, hw + 2, B + 2))
    r.poly(blue, "$blue", stroke="none")
    for piece, fill in ((face, "$red.shade"), (blue, "$blue.shade")):
        dark = shade_split(piece, [-14, B + 1], [hw + 1, -66], least=6)[1]
        if dark:
            r.poly(dark, fill, stroke="none")
    r.rect(-19, T + 12, 38, 8, "$yellow", r=1, stroke="none")
    r.rect(-hw + 12, wt, 2 * hw - 24, wb - wt + 2, "$dark", r=4, stroke="none")
    for x, w in ((-hw + 16, 19), (-8, 16), (hw - 35, 19)):
        r.rect(x, wt + 4, w, wb - wt - 6, "$window", r=2, stroke="none")
    for s in (-1, 1):
        r.rect(s * (hw - 19) - 7, -56, 14, 10, "$lamp", r=1.5, stroke="none")
    r.rect(-8, -33, 16, 11, "$dark", r=2, stroke="none")
    r.draw()
    for k, pid in enumerate(DOORS):
        x = J[pid][0] - dw / 2 + 0.75
        part(r, J, pid).rect(x, dt, dw - 1.5, B - 4 - dt, "$red", r=2, stroke="none")
        r.rect(x + 5, wt + 3, dw - 11.5, 34, "$window", r=1.5, stroke="none")
        r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        q = R * 0.6
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        r.poly([[wx - q, wy], [wx, wy - q], [wx + q, wy], [wx, wy + q]], "$body", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rect((-1 if k == 1 else 1) * P["gx"] - 6, -16, 12, 16, "$tyre", r=2)
        r.draw()


def draw_professional(r, J, P):
    hl, T, B, R, wt, wb, m, hw = (P[k] for k in ("hl", "T", "B", "R", "wt", "wb", "m", "hw"))
    dw, dt, sk = P["dw"], P["dt"], P["sk"]
    for k in (1, 2):
        bx, by = J[f"bogie_{k}"]
        part(r, J, f"bogie_{k}").rect(bx - P["ws"] - 8, by - 6, 2 * P["ws"] + 16, 10, "$bogie", r=2)
        r.rect(bx - 5, by - 3, 10, 7, "$bogie.shade", r=1, stroke="none")
        r.draw("front")
        if k == 1:
            r.rect(-hw + 7, by - 9, 2 * hw - 14, 14, "$bogie", r=2)
        r.draw()
    part(r, J, "body")
    hull = fillet(side_corners(P), [3, 9, 20, 30, 4], n=6)
    r.poly(hull, "$body")
    cut(r, hull, box(P["cab"], T - 2, hl + 2, sk), "$red")
    cut(r, hull, box(-hl - 2, sk, hl + 2, B + 2), "$blue")
    cut(r, hull, box(-hl - 2, B - 5, hl + 2, B + 2), "$blue.shade", stroke="none")
    r.rect(-hl + 2, sk - 6, P["cab"] + hl - 3, 5, "$body.shade", stroke="none")
    r.rect(-hl + 14, T + 6, P["cab"] + hl - 60, 5, "$body.light", r=2, stroke="none")
    r.poly([[-hl + 10, wt], [nose_x(P, wt) - 2.5, wt], [nose_x(P, wb) - 2.5, wb], [-hl + 10, wb]], "$dark",
           stroke="none")
    for x0, x1 in panes(P, 5):
        r.rect(x0, wt + m, x1 - x0, wb - wt - 2 * m, "$window", r=2.5, stroke="none")
        r.poly([[x0 + 4, wt + m + 3], [x0 + 13, wt + m + 3], [x0 + 8, wb - m - 5], [x0 + 4, wb - m - 5]],
               "$window.light", stroke="none")
    r.poly(cab_pane(P, 7), "$window", stroke="none")
    for x in P["doors"]:
        r.rect(x - dw - 1, dt, 2 * dw + 2, B - 4 - dt, "$dark", r=1.5, stroke="none")
        r.rect(x - 11, dt + 2, 5, B - 8 - dt, "$yellow", stroke="none")
    r.poly([[hl - 14, -52], [hl - 3, -52], [hl - 3, -44], [hl - 11, -44]], "$lamp")
    r.draw("front")
    fh = fillet([[-hw + 1, B], [-hw - 1, -66], [-hw + 5, T], [hw - 5, T], [hw + 1, -66], [hw - 1, B]],
                [3, 60, 34, 34, 60, 3], n=8)
    r.poly(fh, "$body")
    face = fillet([[-hw + 6, sk], [-hw + 6, -66], [-hw + 11, T + 7], [hw - 11, T + 7], [hw - 6, -66], [hw - 6, sk]],
                  [0, 40, 28, 28, 40, 0], n=8)
    r.poly(face, "$red")
    cut(r, fh, box(-hw - 2, sk, hw + 2, B + 2), "$blue")
    cut(r, fh, box(-hw - 2, B - 5, hw + 2, B + 2), "$blue.shade", stroke="none")
    cut(r, face, box(-hw, sk - 6, hw, sk), "$red.shade", stroke="none")
    r.rect(-20, T + 11, 40, 9, "$dark", r=2, stroke="none")
    r.rect(-15, T + 13, 30, 5, "$yellow", r=1, stroke="none")
    r.rect(-hw + 10, wt + 1, 2 * hw - 20, wb - wt + 4, "$dark", r=6, stroke="none")
    for x, w in ((-hw + 14, 20), (hw - 34, 20)):
        r.rect(x, wt + 5, w, wb - wt - 4, "$window", r=3, stroke="none")
        r.poly([[x + 3, wt + 8], [x + 10, wt + 8], [x + 6, wb - 3], [x + 3, wb - 3]], "$window.light",
               stroke="none")
    r.rect(-10, wt + 1, 20, sk - 7 - wt - 1, "$red", r=2)
    r.rect(-6.5, wt + 5, 13, wb - wt - 4, "$window", r=2, stroke="none")
    for s in (-1, 1):
        r.rect(s * (hw - 20) - 7.5, -53, 15, 8, "$lamp", r=3)
    r.rect(-7, -28, 14, 11, "$bogie", r=2)
    r.draw()
    for k, pid in enumerate(DOORS):
        x = J[pid][0] - dw / 2 + 0.25
        part(r, J, pid).rect(x, dt, dw - 0.5, B - 4 - dt, "$red", r=1.5)
        r.rect(x + 4.5, wt + 2, dw - 9.5, 36, "$window", r=2)
        r.draw("front").draw()
    for k in (1, 2, 3, 4):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre")
        r.circle(wx, wy, R * 0.62, "$body", stroke="none")
        for a in (0, 120, 240):
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            r.capsule([wx, wy], [wx + c * R * 0.5, wy + s * R * 0.5], 3, fill="$tyre", stroke="none")
        r.draw("front")
        if k in (1, 4):
            r.rect((-1 if k == 1 else 1) * P["gx"] - 5, -15, 10, 15, "$tyre", r=2)
        r.draw()


COLOURS = {
    "rounded": {"body": "#d6dce3", "red": "#e8443a", "blue": "#3d8bff", "window": "#bfe3ff", "dark": "#4a4f5a",
                "bogie": "#a3acb8", "tyre": "#737c89", "lamp": "#fff3dc", "yellow": "#ffd23f", "line": "#2f3a48"},
    "simple": {"body": "#cbd2da", "red": "#e8443a", "blue": "#3d8bff", "window": "#bfe3ff", "dark": "#4a4f5a",
               "bogie": "#a3acb8", "tyre": "#737c89", "lamp": "#fff3dc", "yellow": "#ffd23f", "line": "#4d5a6b"},
    "professional": {"body": "#c4cad1", "red": "#c94a3f", "blue": "#3a7cc4", "window": "#b9d6ee",
                     "dark": "#424851", "bogie": "#7a828e", "tyre": "#555a63", "lamp": "#f8efdc",
                     "yellow": "#e2b843", "line": "#434b56"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": ("#ffd84a", 11), "simple": ("#ffcf3a", 10), "professional": ("#f2c94c", 9)}
LAMP_Y = {"rounded": (-54, -54), "simple": (-49, -51), "professional": (-48, -49)}


def build(style: str) -> Rig:
    """One style of the metro car: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Metro", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.view("front", {pid: {"swap": "front"} for pid in SKELETON})
    slide = P["dw"] * OPEN_SLIDE
    shut = {pid: {"x": 0} for pid in DOORS}
    apart = {pid: {"x": in_px(-slide if k % 2 == 0 else slide)} for k, pid in enumerate(DOORS)}
    r.state("off", shut)
    r.state("on", shut)
    r.state("open", apart)
    r.state("on@front", shut)
    colour, rad = GLOW[style]
    side_y, front_y = LAMP_Y[style]
    lamp_x = P["hw"] - (20 if style == "professional" else 19)
    # the near headlamp, and the far one just ahead of it (in the front view: the two sides)
    for pid, at, s in (("glow", (P["hl"] - 9, side_y), -1), ("glow_2", (P["hl"] + 1, side_y), 1)):
        r.glow(at, rad, colour, states=("on",), rays=0, parent="body", z=3 if s < 0 else -5, pid=pid)
        r.glow((s * lamp_x, front_y), rad, colour, states=("on",), rays=0, pid=pid, view="front")
        r.data["views"]["front"][pid]["z"] = 3
    r.data["description"] = (f"{style.capitalize()} metro car (subway / underground train): a long low silver car "
                             "with a red cab end, a dark window band, two red double doors, a blue skirt band and "
                             "two bogies of small wheels, no pantograph; side view facing right; front view of the "
                             "arched cab end (windscreen round a middle door, lit destination strip, two "
                             "headlamps); rolls with spinning wheels (drive); states off / on (headlamps glow) / "
                             "open (both double doors slide apart: dark doorway with a yellow pole).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "metro"),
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
        sheet.save(os.path.join(a.out, f"metro-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
