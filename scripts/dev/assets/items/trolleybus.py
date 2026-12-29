#!/usr/bin/env python3
"""Trolleybus in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the hull) + wheel_1 (rear axle) + wheel_2 (front axle) + door (front) and door_2
  (middle), folding doors hinged on their front edge (scale_x) + pole_r / pole_l (the near and the far trolley
  pole, each joint at its base on the roof, trailing back and up to the wires);
- ``PROPS``: proportions per style (length, roof, tyres, axles, window band, doors, poles, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes, side and front;
- ``build(style)``: skeleton + drawing + metadata + front view + states + colour variants.

    python scripts/dev/assets/items/trolleybus.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/trolleybus.py --style simple --save

States: ``closed`` (doors shut, poles up: the rest drawing), ``open`` (both doors folded), ``poles_down`` (doors
shut, poles laid along the roof). Real size: an 11 m bus 3.3 m tall, 5 m to the pole tips.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, clip, even, fillet, thick  # noqa: E402

META = dict(id="trolleybus", name="trolleybus", emoji="1F68E", group="travel_places", subgroup="transport-ground",
            tags=["trolleybus", "trolley bus", "electric bus", "bus", "vehicle", "transport", "public transport",
                  "city", "road"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 500, "w": 1100, "d": 255}, drawn="side",
            main="body", tier=2, aliases=["trolley bus", "trackless trolley", "trolley coach"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "door": ("body", 3, "door"), "door_2": ("body", 3, None),
            "pole_r": ("body", -2, None), "pole_l": ("body", -3, None)}

# L length, H roof, R tyre, a1 / a2 axles, sill, wt / wb window top / foot, band the cream strip, d / m the front and
# middle doorway, pr / pl pole bases, pa pole angle, pt pole tip height, pw pole width, W front width
PROPS = {
    "rounded": {"L": 300, "H": 104, "R": 22, "a1": -88, "a2": 60, "sill": 15, "wt": 87, "wb": 56, "band": (93, 50),
                "d": (90, 120), "m": (-29, 1), "pr": -26, "pl": 68, "pa": 30, "pt": 156, "pw": 5, "W": 90, "fp": 24},
    "simple": {"L": 332, "H": 101, "R": 19, "a1": -98, "a2": 78, "sill": 14, "wt": 86, "wb": 55, "band": (92, 49),
               "d": (108, 136), "m": (-26, 2), "pr": -4, "pl": 58, "pa": 23, "pt": 154, "pw": 5, "W": 84, "fp": 15},
    "professional": {"L": 364, "H": 101, "R": 17, "a1": -106, "a2": 102, "sill": 12, "wt": 88, "wb": 54,
                     "band": (93, 48), "d": (130, 157), "m": (-22, 5), "pr": -6, "pl": 58, "pa": 17, "pt": 153,
                     "pw": 5.6, "W": 80, "fp": 14},
}
FOLDED = 0.16
LAID = 0.12


def joints(P):
    y = -P["H"] - 6
    return {"body": (0, -P["H"] * 0.45), "wheel_1": (P["a1"], -P["R"]), "wheel_2": (P["a2"], -P["R"]),
            "door": (P["d"][1], -P["sill"]), "door_2": (P["m"][1], -P["sill"]),
            "pole_r": (P["pr"], y), "pole_l": (P["pl"], y)}


def part(r, J, pid, z=None):
    parent, z0, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z0 if z is None else z)


def bottom_line(P, gap, step):
    """The hull's bottom edge, front to rear, with both wheel arches cut in."""
    R, sill, out = P["R"], P["sill"], []
    ar = R + gap
    for ax in (P["a2"], P["a1"]):
        out += [[ax + ar, -sill]]
        out += [[ax + ar * math.cos(math.radians(t)), -R - ar * math.sin(math.radians(t))]
                for t in range(0, 181, step)]
        out += [[ax - ar, -sill]]
    return out


def panes(x0, x1, n, gap):
    """n equal window panes between x0 and x1 with ``gap`` px pillars: [(x, w), ...]."""
    w = (x1 - x0 - gap * (n - 1)) / n
    return [(x0 + i * (w + gap), w) for i in range(n)]


def windows(P, left, n1, n2, gap, pad):
    """Panes behind and ahead of the middle door."""
    return panes(left, P["m"][0] - pad, n1, gap) + panes(P["m"][1] + pad, P["d"][0] - pad, n2, gap)


def band(P, hull, fill, r, **kw):
    """The cream strip round the windows: the hull between the two band heights."""
    top, foot = P["band"]
    x = P["L"]
    r.poly(clip(hull, [(-x, -top), (x, -top), (x, -foot), (-x, -foot)]), fill, **kw)


def pole_tip(P, base):
    """Tip of a raised pole: back (left) and up from its base at the pole angle."""
    x, y = base
    rise = P["pt"] + y
    return x - rise / math.tan(math.radians(P["pa"])), -P["pt"]


def draw_rounded(r, J, P):
    L, H, sill, wt, wb, R = P["L"], P["H"], P["sill"], P["wt"], P["wb"], P["R"]
    hx, w2, fp = L / 2, P["W"] / 2, P["fp"]
    for pid, tone, s in (("pole_l", "$pole.shade", 1), ("pole_r", "$pole", -1)):
        base = J[pid]
        tip = pole_tip(P, base)
        part(r, J, pid)
        r.capsule(base, tip, P["pw"], P["pw"], tone)
        r.circle(tip[0], tip[1] + 1, 5.5, tone)
        r.rrect(base[0] - 12, -H - 9, 24, 14, 6, tone)
        r.draw("front").capsule((s * fp, -H - 4), (s * fp, -P["pt"] + 1), P["pw"], P["pw"], "$pole")
        r.circle(s * fp, -P["pt"] + 1, 5.5, "$pole").draw()
    part(r, J, "body")
    hull = even(fillet([[-hx, -sill], [-hx, -H], [hx - 8, -H], [hx, -H + 30], [hx, -sill]], [12, 22, 24, 30, 12], 6), 3)
    r.poly(hull, "$body", smooth=True)
    band(P, hull, "$cream", r, stroke="none")
    r.rrect(-hx + 8, -sill - 11, L - 16, 10, 5, "$body.shade", stroke="none")
    for x, w in windows(P, -hx + 14, 2, 2, 9, 9):
        r.rrect(x, -wt, w, wt - wb, 8, "$window", stroke="none")
    r.rrect(P["d"][1] + 6, -wt, hx - P["d"][1] - 12, wt - wb + 4, 7, "$window", stroke="none")
    for a, b in (P["d"], P["m"]):
        r.rrect(a, -wt, b - a, wt - sill - 4, 6, "$inside", stroke="none")
    r.ellipse(hx - 9, -sill - 20, 5, 6, "$lamp", stroke="none")
    r.ellipse(-hx + 8, -sill - 22, 4, 7, "$tail", stroke="none")
    r.rrect(hx - 24, -sill - 10, 21, 9, 4.5, "$bumper", stroke="none")
    r.rrect(-hx + 3, -sill - 10, 20, 9, 4.5, "$bumper", stroke="none")
    r.draw("front")
    front = even(fillet([[-w2, -sill], [-w2, -H], [w2, -H], [w2, -sill]], [10, 20, 20, 10], 6), 3)
    r.poly(front, "$body", smooth=True)
    band(P, front, "$cream", r, stroke="none")
    r.rrect(-w2 + 8, -wt, P["W"] - 16, wt - wb + 4, 10, "$window", stroke="none")
    r.rrect(-w2 + 6, -sill - 11, P["W"] - 12, 10, 5, "$body.shade", stroke="none")
    for s in (-1, 1):
        r.circle(s * (w2 - 14), -sill - 21, 6, "$lamp", stroke="none")
    r.rrect(-w2 + 3, -sill - 10, P["W"] - 6, 9, 4.5, "$bumper", stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}", 2).circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.48, "$hub", stroke="none")
        r.capsule([wx - R * 0.3, wy], [wx + R * 0.3, wy], R * 0.19, R * 0.19, "$hub.shade", stroke="none")
        r.draw("front").rrect(s * (w2 - 13) - 8, -sill - 6, 16, sill + 6, 5, "$tyre").draw()
    for pid, (a, b) in (("door", P["d"]), ("door_2", P["m"])):
        part(r, J, pid)
        r.rrect(a, -wt, b - a, wt - sill - 4, 6, "$body", stroke="none")
        r.rrect(a + 5, -wt + 5, b - a - 10, 26, 4, "$window", stroke="none")
        r.rrect(a + 5, -wt + 36, b - a - 10, wt - sill - 50, 4, "$window", stroke="none")
        r.draw("front").draw()


def draw_simple(r, J, P):
    L, H, sill, wt, wb, R = P["L"], P["H"], P["sill"], P["wt"], P["wb"], P["R"]
    hx, w2, fp, pw = L / 2, P["W"] / 2, P["fp"], P["pw"]
    for pid, tone, s in (("pole_l", "$pole.shade", 1), ("pole_r", "$pole", -1)):
        base = J[pid]
        tx, ty = pole_tip(P, base)
        part(r, J, pid)
        r.poly(thick([base, (tx, ty)], pw, join="mitre", cap="butt"), tone)
        r.rrect(tx - 8, ty - 3, 14, 7, 1, tone)
        r.poly([[base[0] - 13, -H + 3], [base[0] - 8, -H - 9], [base[0] + 8, -H - 9], [base[0] + 13, -H + 3]], tone)
        r.draw("front").rrect(s * fp - pw / 2, -P["pt"], pw, P["pt"] - H + 3, 0.5, "$pole")
        r.rrect(s * fp - 5, -P["pt"] - 3, 10, 8, 1, "$pole").draw()
    part(r, J, "body")
    top = [[-hx, -sill - 2], [-hx, -H], [hx - 9, -H], [hx, -H + 24], [hx, -sill - 2]]
    raw = top + bottom_line(P, 3, 30)
    hull = fillet(raw, [3, 5, 4, 3, 3] + [0] * (len(raw) - 5), 3)
    r.poly(hull, "$body")
    band(P, fillet(top, [3, 5, 4, 3, 3], 3), "$cream", r, stroke="none")
    a1, a2, ar = P["a1"], P["a2"], R + 3
    for x0, x1 in ((-hx + 3, a1 - ar - 1), (a1 + ar + 2, a2 - ar - 1), (a2 + ar + 2, hx - 3)):
        r.poly([[x0, -sill - 12], [x1, -sill - 12], [x1, -sill - 3], [x0, -sill - 3]], "$body.shade", stroke="none")
    for x, w in windows(P, -hx + 11, 3, 2, 7, 7):
        r.rrect(x, -wt, w, wt - wb, 2, "$window", stroke="none")
    r.poly([[P["d"][1] + 5, -wt], [hx - 8, -wt], [hx - 4, -wb], [P["d"][1] + 5, -wb]], "$window", stroke="none")
    for a, b in (P["d"], P["m"]):
        r.rrect(a, -wt, b - a, wt - sill - 3, 2, "$inside", stroke="none")
    r.rrect(hx - 11, -sill - 25, 8, 9, 1, "$lamp", stroke="none")
    r.rrect(-hx + 3, -sill - 27, 7, 12, 1, "$tail", stroke="none")
    r.rrect(hx - 18, -sill - 11, 18, 9, 1.5, "$bumper", stroke="none")
    r.rrect(-hx, -sill - 11, 16, 9, 1.5, "$bumper", stroke="none")
    r.draw("front")
    front = fillet([[-w2, -sill + 2], [-w2, -H], [w2, -H], [w2, -sill + 2]], [3, 6, 6, 3], 3)
    r.poly(front, "$body")
    band(P, front, "$cream", r, stroke="none")
    r.rrect(-w2 + 7, -wt, P["W"] - 14, wt - wb, 2, "$window", stroke="none")
    r.poly([[-w2 + 2, -sill - 11], [w2 - 2, -sill - 11], [w2 - 2, -sill], [-w2 + 2, -sill]], "$body.shade",
           stroke="none")
    for s in (-1, 1):
        r.rrect(s * (w2 - 13) - 6, -sill - 26, 12, 9, 1.5, "$lamp", stroke="none")
    r.rrect(-w2 + 2, -sill - 10, P["W"] - 4, 9, 1.5, "$bumper", stroke="none")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$hub", stroke="none")
        r.rrect(wx - R * 0.36, wy - R * 0.08, R * 0.72, R * 0.16, 0.5, "$hub.shade", stroke="none")
        r.rrect(wx - R * 0.08, wy - R * 0.36, R * 0.16, R * 0.72, 0.5, "$hub.shade", stroke="none")
        r.draw("front").rrect(s * (w2 - 13) - 8, -sill - 4, 16, sill + 4, 2, "$tyre").draw()
    for pid, (a, b) in (("door", P["d"]), ("door_2", P["m"])):
        part(r, J, pid)
        r.rrect(a, -wt, b - a, wt - sill - 3, 2, "$body", stroke="none")
        r.rrect(a + 4, -wt + 4, b - a - 8, 27, 1.5, "$window", stroke="none")
        r.rrect(a + 4, -wt + 35, b - a - 8, wt - sill - 46, 1.5, "$window", stroke="none")
        r.draw("front").draw()


def draw_professional(r, J, P):
    L, H, sill, wt, wb, R = P["L"], P["H"], P["sill"], P["wt"], P["wb"], P["R"]
    hx, w2, fp, pw = L / 2, P["W"] / 2, P["fp"], P["pw"]
    for pid, tone, s in (("pole_l", "$pole.shade", 1), ("pole_r", "$pole", -1)):
        base = J[pid]
        tx, ty = pole_tip(P, base)
        part(r, J, pid)
        r.poly(thick([base, (tx, ty)], pw, join="mitre", cap="butt"), tone)
        r.rrect(tx - 6, ty - 3, 11, 5.5, 1.5, tone)
        r.poly(fillet([[base[0] - 16, -H + 2], [base[0] - 11, -H - 8], [base[0] + 9, -H - 8], [base[0] + 14, -H + 2]],
                      [0, 2, 2, 0], 3), tone)
        r.draw("front").poly([[s * fp - 3.4, -H + 2], [s * fp - 2.6, -P["pt"]], [s * fp + 2.6, -P["pt"]],
                              [s * fp + 3.4, -H + 2]], "$pole")
        r.rrect(s * fp - 3.5, -P["pt"] - 3, 7, 6, 1.5, "$pole")
        r.rrect(s * fp - 7, -H - 6, 14, 8, 1.5, "$pole").draw()
    part(r, J, "body")
    top = [[-hx + 2, -sill - 2], [-hx, -sill - 20], [-hx, -H + 4], [-hx + 6, -H], [hx - 12, -H], [hx - 5, -H + 6],
           [hx, -H + 42], [hx, -sill - 2]]
    raw = top + bottom_line(P, 2.5, 20)
    r.poly(fillet(raw, [2, 0, 4, 4, 6, 6, 3, 2] + [0] * (len(raw) - 8), 4), "$body")
    band(P, fillet(top, [2, 0, 4, 4, 6, 6, 3, 2], 4), "$cream", r)
    a1, a2, ar = P["a1"], P["a2"], R + 2.5
    for x0, x1 in ((-hx + 3, a1 - ar - 1), (a1 + ar + 2, a2 - ar - 1), (a2 + ar + 2, hx - 2)):
        r.poly([[x0, -sill - 12], [x1, -sill - 12], [x1, -sill - 3], [x0, -sill - 3]], "$body.shade", stroke="none")
    r.poly([[-hx + 7, -H + 2], [hx - 15, -H + 2], [hx - 12, -H + 7], [-hx + 7, -H + 7]], "$body.light", stroke="none")
    for x, w in windows(P, -hx + 9, 4, 3, 5, 6):
        r.rrect(x, -wt, w, wt - wb, 2, "$window")
        r.poly([[x + 4, -wt + 3], [x + 9, -wt + 3], [x + 5, -wb - 4], [x + 2, -wb - 4]], "#ffffff", stroke="none",
               opacity=0.55)
    r.poly([[P["d"][1] + 4, -wt], [hx - 8, -wt], [hx - 3, -wb], [P["d"][1] + 4, -wb]], "$window")
    for a, b in (P["d"], P["m"]):
        r.rrect(a, -wt - 1, b - a, wt - sill - 1, 2, "$inside", stroke="none")
    r.rrect(hx - 8, -sill - 24, 7, 8, 1.5, "$lamp")
    r.rrect(-hx + 1, -sill - 30, 5, 14, 1.5, "$tail")
    r.rrect(hx - 21, -sill - 11, 21, 8, 2, "$bumper")
    r.rrect(-hx, -sill - 11, 20, 8, 2, "$bumper")
    r.draw("front")
    front = fillet([[-w2 + 1, -sill + 2], [-w2, -H + 6], [-w2 + 5, -H], [w2 - 5, -H], [w2, -H + 6],
                    [w2 - 1, -sill + 2]], [2, 4, 3, 3, 4, 2], 4)
    r.poly(front, "$body")
    band(P, front, "$cream", r)
    r.poly([[-w2 + 2, -sill - 13], [w2 - 2, -sill - 13], [w2 - 2, -sill + 1], [-w2 + 2, -sill + 1]], "$body.shade",
           stroke="none")
    r.rrect(-w2 + 6, -wt, P["W"] - 12, 10, 1.5, "$inside")
    r.rrect(-w2 + 14, -wt + 2.5, P["W"] - 28, 5, 1, "$lamp", stroke="none")
    r.rrect(-w2 + 6, -wt + 11, P["W"] - 12, wt - wb - 9, 2, "$window")
    r.poly([[-w2 + 13, -wt + 14], [-w2 + 21, -wt + 14], [-w2 + 15, -wb - 2], [-w2 + 10, -wb - 2]], "#ffffff",
           stroke="none", opacity=0.6)
    for s in (-1, 1):
        r.rrect(s * (w2 - 12) - 6, -sill - 26, 12, 8, 2, "$lamp")
    r.rrect(-12, -sill - 22, 24, 6, 1, "$cream")
    r.rrect(-w2, -sill - 10, P["W"], 8, 2, "$bumper")
    r.draw()
    for k, s in ((1, -1), (2, 1)):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.56, "$hub")
        r.circle(wx, wy, R * 0.2, "$hub.shade", stroke="none")
        r.ellipse(wx - R * 0.2, wy - R * 0.28, R * 0.2, R * 0.14, "#ffffff", rotate=-35, stroke="none", opacity=0.8)
        r.draw("front").rrect(s * (w2 - 12) - 7, -sill - 3, 14, sill + 3, 2, "$tyre").draw()
    for pid, (a, b) in (("door", P["d"]), ("door_2", P["m"])):
        part(r, J, pid)
        hgt, half = wt - sill - 1, (b - a) / 2
        r.rrect(a, -wt - 1, b - a, hgt, 2, "$body")
        for x in (a + 3, a + half + 1.5):
            r.rrect(x, -wt + 2, half - 4.5, hgt - 10, 1.5, "$window")
        r.draw("front").draw()


COLOURS = {
    "rounded": {"body": "#5cc46a", "cream": "#fff3dc", "window": "#bfe3ff", "pole": "#9aa3ad", "tyre": "#575d68",
                "hub": "#d7dde4", "lamp": "#fff8c4", "tail": "#e8443a", "bumper": "#9aa3ad", "inside": "#4a4f5a",
                "line": "#1f4a24"},
    "simple": {"body": "#5cc46a", "cream": "#fff3dc", "window": "#bfe3ff", "pole": "#9aa3ad", "tyre": "#575d68",
               "hub": "#b8c4d2", "lamp": "#fff8c4", "tail": "#e8443a", "bumper": "#9aa3ad", "inside": "#4a4f5a",
               "line": "#2e7a38"},
    "professional": {"body": "#4e9a58", "cream": "#f8efdc", "window": "#b9d6ee", "pole": "#9b9ea3",
                     "tyre": "#555a63", "hub": "#c4cad1", "lamp": "#fff4c8", "tail": "#c94a3f", "bumper": "#6b7078",
                     "inside": "#555a63", "line": "#1f3e23"},
}
VARIANTS = {
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#891710"),
            "professional": ("#c94a3f", "#501d19")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull with big chunky wheels and short stubby poles",
        "simple": "a cut-card block hull with crisp windows and straight poles",
        "professional": "a real-ratio city trolleybus with a pane row, roof gloss and long thin poles"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Trolleybus", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    front = {pid: {"swap": "front"} for pid in SKELETON}
    for pid in ("wheel_1", "wheel_2"):
        front[pid]["z"] = -1
    r.view("front", front)
    poles, doors = ("pole_r", "pole_l"), ("door", "door_2")
    for name, fold, down in (("closed", 1, 0), ("open", FOLDED, 0), ("poles_down", 1, 1)):
        side = {d: {"scale_x": fold} for d in doors}
        side.update({p: {"rotate": -P["pa"] * down, "scale_y": 1} for p in poles})
        r.state(name, side)
        head = {d: {"swap": "front", "scale_x": 1} for d in doors}
        head.update({p: {"swap": "front", "rotate": 0, "scale_y": LAID if down else 1} for p in poles})
        r.state(f"{name}@front", head)
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} green and cream trolleybus, side view facing right: {LOOK[style]}; "
                             "two trolley poles trail back and up from the roof to the overhead wires (not drawn); "
                             f"front view; colour variants {', '.join(VARIANTS)}. States closed / open (front and "
                             "middle doors fold) and poles_down (poles laid along the roof); drives with spinning "
                             "wheels.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I4",
                                                  "trolleybus"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"trolleybus-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
