#!/usr/bin/env python3
""""motor_scooter" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: rear cowl, step-through floor, leg shield, headset, front fender) + wheel_1 (rear
  axle) + wheel_2 (front axle) + lid (the seat, hinged at its front end over the storage box) + saddle (drawing-less
  spot on the seat top: attach a rider there), the same in every style;
- ``PROPS``: proportions per style (tyre radius, axles, floor, cowl, shield, seat, front width);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded soft toy hull, simple cut-card blocks, professional
  real-ratio scooter) plus the front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (off, on = headlamp lit, open = seat up)
  + colour variants.

    python scripts/dev/assets/items/motor_scooter.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/motor_scooter.py --style simple --save

Vehicle template: drawn side facing right, wheels as parts that spin about their axles (drive clip), front view
as swaps. Real size: a step-through motor scooter, 115 cm to the handlebar, 180 cm long, 70 cm across the bars.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="motor_scooter", name="motor scooter", emoji="1F6F5", group="travel_places",
            subgroup="transport-ground", tags=["motor scooter", "scooter", "moped", "vespa", "vehicle", "transport",
                                               "road", "two-wheeler"],
            kind="vehicle", template="vehicle_wheeled", size_cm={"h": 115, "w": 180, "d": 70}, drawn="side",
            main="body", tier=1, aliases=["scooter", "moped", "motorscooter"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "lid": ("body", 2, "lid"), "saddle": ("lid", 3, None)}

PROPS = {
    "rounded": {"R": 25, "a1": -66, "a2": 72, "ft": 34, "fb": 20, "cb": 40, "ct": 84, "xr": -106, "sh": 104,
                "hx": 58, "hy": 112, "s0": -94, "s1": -26, "st": 97, "W": 86, "sw": 24},
    "simple": {"R": 22, "a1": -66, "a2": 72, "ft": 32, "fb": 18, "cb": 36, "ct": 82, "xr": -104, "sh": 104,
               "hx": 58, "hy": 112, "s0": -92, "s1": -26, "st": 94, "W": 82, "sw": 22},
    "professional": {"R": 20, "a1": -68, "a2": 74, "ft": 28, "fb": 16, "cb": 34, "ct": 80, "xr": -104, "sh": 104,
                     "hx": 58, "hy": 112, "s0": -92, "s1": -24, "st": 90, "W": 80, "sw": 21},
}
OPEN = 58


def joints(P):
    return {"body": (0, -P["ct"] * 0.6), "wheel_1": (P["a1"], -P["R"]), "wheel_2": (P["a2"], -P["R"]),
            "lid": (P["s1"] - 5, -P["ct"]), "saddle": ((P["s0"] + P["s1"]) / 2, -P["st"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arc(cx, cy, rad, a0, a1, step):
    """Points on a circle from angle a0 to a1 (degrees, 0 = right, 90 = down: y down)."""
    n = max(2, int(abs(a1 - a0) / step))
    return [[cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))] for i in range(n + 1)]


def fender(P, gap, thick, a0=195, a1=345, step=10):
    """The front fender: a band arching over the front tyre (outer rim, then the inner rim back)."""
    cx, cy = P["a2"], -P["R"]
    out = arc(cx, cy, P["R"] + gap + thick, a0, a1, step)
    inn = arc(cx, cy, P["R"] + gap, a1, a0, step)
    return out + inn


def side_hull(P):
    """The side silhouette's corner points (rear cowl, floor, leg shield up to the headset), clockwise from the
    cowl's lower rear."""
    R, a1, ft, fb, cb, ct, xr, sh, hx = P["R"], P["a1"], P["ft"], P["fb"], P["cb"], P["ct"], P["xr"], P["sh"], \
        P["hx"]
    return [[a1 - R - 6, -cb], [xr, -cb - 16], [xr + 10, -ct + 2], [a1 + 10, -ct - 4], [P["s1"] - 2, -ct + 2],
            [-14, -ft - 22], [-8, -ft], [hx - 22, -ft], [hx - 16, -ft - 14], [hx - 12, -sh], [hx + 10, -sh],
            [hx + 16, -sh + 30], [hx + 12, -ft - 12], [hx + 2, -fb], [-12, -fb], [a1 + R + 8, -cb + 2]]


def front_hull(P, bulge):
    """The front view's leg shield with the side cowls bulging out low behind it, clockwise from the lower left
    (the shield's bottom edge sits just under the fender top)."""
    R, sw, cb, ct, sh = P["R"], P["sw"], P["cb"], P["ct"], P["sh"]
    return [[-sw - 2, -2 * R - 2], [-sw - bulge, -cb - 8], [-sw - bulge - 2, -ct * 0.72], [-sw - 4, -ct + 2],
            [-sw + 6, -sh], [sw - 6, -sh], [sw + 4, -ct + 2], [sw + bulge + 2, -ct * 0.72], [sw + bulge, -cb - 8],
            [sw + 2, -2 * R - 2]]


def cowl_sides(P, bulge):
    """The far-set cowl sides seen past the shield in the front view (shade patches inside the bulges)."""
    R, sw, cb, ct = P["R"], P["sw"], P["cb"], P["ct"]
    return [[[s * (sw + 1), -2 * R - 6], [s * (sw + bulge - 3), -cb - 8], [s * (sw + bulge - 1), -ct * 0.72],
             [s * (sw - 1), -ct + 8]] for s in (-1, 1)]


def draw_rounded(r, J, P):
    R, a1, a2, ct, hx, hy = P["R"], P["a1"], P["a2"], P["ct"], P["hx"], P["hy"]
    part(r, J, "body")
    r.poly(soft(side_hull(P), [10, 14, 18, 20, 14, 10, 8, 6, 8, 8, 10, 14, 10, 8, 6, 8], 40), "$body", smooth=True)
    r.poly(even(fillet(fender(P, 3, 9), 3), 3), "$body", smooth=True)
    r.capsule([hx - 2, -hy + 4], [hx - 20, -hy - 6], 4.5, 4.5, "$seat")
    r.ellipse(hx, -hy, 16, 10, "$body")
    r.rrect(P["s0"] + 12, -ct + 2, P["s1"] - P["s0"] - 26, 8, 4, "$inside", stroke="none")
    r.circle(hx + 9, -hy, 5.5, "$lamp", stroke="none")
    r.rrect(P["xr"] + 6, -ct * 0.66 - 6, 8, 11, 4, "$tail", stroke="none")
    W, sw = P["W"], P["sw"]
    r.draw("front")
    r.poly(soft(front_hull(P, 12), [6, 12, 12, 10, 10, 10, 10, 12, 12, 6], 40), "$body", smooth=True)
    r.capsule([-W / 2 + 4, -hy - 4], [W / 2 - 4, -hy - 4], 4.5, 4.5, "$trim")
    r.rrect(-14, -2 * R - 8, 28, 22, 10, "$body")
    r.ellipse(0, -hy, 20, 11, "$body")
    for side in cowl_sides(P, 12):
        r.poly(side, "$body.shade", stroke="none")
    for s in (-1, 1):
        r.capsule([s * (W / 2 - 4), -hy - 4], [s * (W / 2 - 12), -hy - 4], 4.5, 4.5, "$seat", stroke="none")
    r.circle(0, -hy, 7, "$lamp", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}")
        r.circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.5, "$hub", stroke="none")
        r.capsule([wx - R * 0.3, wy], [wx + R * 0.3, wy], R * 0.12, R * 0.12, "$hub.shade", stroke="none")
        r.draw("front").rrect(-8, -2 * R, 16, 2 * R, 8, "$tyre").draw()
    part(r, J, "lid")
    s0, s1, st = P["s0"], P["s1"], P["st"]
    r.poly(soft([[s0, -ct + 2], [s0 + 2, -st], [s1 - 4, -st + 2], [s1 + 2, -ct + 3]], [5, 7, 7, 4], 24), "$seat",
           smooth=True)
    r.draw("front").draw()
    r.draw("raised@front").rrect(-17, -hy - 32, 34, 28, 9, "$seat").draw()
    part(r, J, "saddle")


def draw_simple(r, J, P):
    R, a1, a2, ct, hx, hy = P["R"], P["a1"], P["a2"], P["ct"], P["hx"], P["hy"]
    part(r, J, "body")
    hull = side_hull(P)
    r.poly(fillet(hull, [3, 4, 5, 6, 4, 3, 3, 3, 3, 3, 3, 4, 3, 3, 3, 3], 3), "$body")
    r.poly(fillet(fender(P, 3, 7, 200, 340, 28), 1.5, 2), "$body")
    r.poly([[hx - 4, -hy + 2], [hx - 22, -hy - 4], [hx - 22, -hy - 10], [hx - 4, -hy - 5]], "$seat")
    r.poly(fillet([[hx - 14, -hy + 6], [hx - 12, -hy - 8], [hx + 14, -hy - 8], [hx + 16, -hy + 6]], 2.5, 2),
           "$body")
    cowl = [[a1 - R - 6, -P["cb"]], [P["xr"], -P["cb"] - 16], [P["xr"] + 10, -ct + 2], [a1 + 10, -ct - 4],
            [P["s1"] - 2, -ct + 2], [-14, -P["ft"] - 22], [-12, -P["cb"] + 2]]
    _, dark = shade_split(cowl, [P["xr"], -P["cb"] - 2], [-14, -ct + 14], least=6)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    shield = [[hx - 16, -P["ft"] - 14], [hx - 12, -P["sh"] + 4], [hx + 9, -P["sh"] + 4], [hx + 14, -P["sh"] + 30],
              [hx + 11, -P["ft"] - 12]]
    _, dark = shade_split(shield, [hx + 14, -P["sh"] + 16], [hx - 4, -P["ft"] - 14], least=6)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    r.rect(P["s0"] + 12, -ct + 3, P["s1"] - P["s0"] - 26, 7, "$inside", stroke="none")
    r.rect(hx + 7, -hy - 4, 6, 7, "$lamp", stroke="none")
    r.rect(P["xr"] + 4, -ct * 0.66 - 6, 7, 10, "$tail", stroke="none")
    W, sw = P["W"], P["sw"]
    r.draw("front")
    fh = front_hull(P, 11)
    r.poly(fillet(fh, 3, 3), "$body")
    r.rect(-W / 2 + 2, -hy - 8, W - 4, 7, "$trim", r=1)
    r.poly(fillet([[-12, -2 * R + 12], [-13, -2 * R - 6], [13, -2 * R - 6], [12, -2 * R + 12]], 2.5, 2), "$body")
    r.poly(fillet([[-18, -hy + 7], [-16, -hy - 9], [16, -hy - 9], [18, -hy + 7]], 2.5, 2), "$body")
    _, dark = shade_split(fh, [sw + 10, -ct + 4], [-sw - 2, -2 * R - 2], least=6)
    if dark:
        r.poly(dark, "$body.shade", stroke="none")
    for side in cowl_sides(P, 11)[:1]:
        r.poly(side, "$body.shade", stroke="none")
    for s in (-1, 1):
        r.rect(min(s * (W / 2 - 2), s * (W / 2 - 14)), -hy - 8, 12, 7, "$seat", r=1, stroke="none")
    r.rect(-6, -hy - 4, 12, 8, "$lamp", stroke="none")
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.52, "$hub", stroke="none")
        r.rect(wx - R * 0.38, wy - R * 0.12, R * 0.76, R * 0.24, "$hub.shade", stroke="none")
        r.rect(wx - R * 0.12, wy - R * 0.38, R * 0.24, R * 0.76, "$hub.shade", stroke="none")
        r.draw("front").rect(-7, -2 * R, 14, 2 * R, "$tyre", r=2).draw()
    part(r, J, "lid")
    s0, s1, st = P["s0"], P["s1"], P["st"]
    r.poly(fillet([[s0, -ct + 2], [s0 + 2, -st], [s1 - 6, -st], [s1 + 2, -ct + 3]], [2, 3, 3, 2], 3), "$seat")
    r.draw("front").draw()
    r.draw("raised@front").rect(-16, -hy - 30, 32, 26, "$seat", r=2).draw()
    part(r, J, "saddle")


def draw_professional(r, J, P):
    R, a1, a2, ct, hx, hy = P["R"], P["a1"], P["a2"], P["ct"], P["hx"], P["hy"]
    part(r, J, "body")
    hull = spline(side_hull(P), 5)
    r.poly(hull, "$body")
    r.poly(fillet(fender(P, 2.5, 6, 195, 345, 8), 1.5, 2), "$body")
    r.capsule([hx - 4, -hy + 1], [hx - 22, -hy - 5], 3, 3, "$seat")
    r.poly(fillet([[hx - 14, -hy + 6], [hx - 12, -hy - 7], [hx + 12, -hy - 8], [hx + 16, -hy + 4],
                   [hx + 12, -hy + 7]], [2, 3, 4, 3, 2], 3), "$body")
    for win in ([[-200, -P["cb"] - 6], [-12, -P["cb"] - 6], [-12, 0], [-200, 0]],
                [[-12, -P["fb"] - 6], [200, -P["fb"] - 6], [200, 0], [-12, 0]]):
        pc = clip(hull, win)
        if pc:
            r.poly(pc, "$body.shade", stroke="none")
    r.poly(spline([[P["xr"] + 14, -ct + 6], [a1 + 8, -ct], [P["s1"] - 8, -ct + 4], [a1 + 8, -ct + 4]], 5),
           "$body.light", stroke="none")
    r.poly([[hx - 9, -P["sh"] + 8], [hx - 5, -P["sh"] + 8], [hx - 9, -P["ft"] - 22], [hx - 12, -P["ft"] - 22]],
           "$body.light", stroke="none")
    r.rrect(-6, -P["ft"] - 2, hx - 30, 3, 1, "$trim", stroke="none")
    r.rrect(P["s0"] + 12, -ct + 3, P["s1"] - P["s0"] - 26, 6, 1.5, "$inside", stroke="none")
    r.ellipse(hx + 10, -hy, 4, 5, "$lamp")
    r.rrect(P["xr"] + 3, -ct * 0.62 - 6, 6, 10, 2, "$tail")
    W, sw = P["W"], P["sw"]
    r.draw("front")
    fhull = spline(front_hull(P, 10), 5)
    r.poly(fhull, "$body")
    r.capsule([-W / 2 + 3, -hy - 5], [W / 2 - 3, -hy - 5], 2.5, 2.5, "$trim")
    r.poly(fillet([[-10, -2 * R + 12], [-11, -2 * R - 5], [11, -2 * R - 5], [10, -2 * R + 12]], 3, 3), "$body")
    r.poly(fillet([[-17, -hy + 6], [-15, -hy - 8], [15, -hy - 8], [17, -hy + 6]], 3, 3), "$body")
    r.poly(cowl_sides(P, 10)[1], "$body.shade", stroke="none")
    r.poly(clip(fhull, [[-200, -2 * R - 9], [200, -2 * R - 9], [200, 0], [-200, 0]]), "$body.shade",
           stroke="none")
    r.poly(cowl_sides(P, 10)[0], "$body.light", stroke="none")
    for s in (-1, 1):
        r.capsule([s * (W / 2 - 3), -hy - 5], [s * (W / 2 - 12), -hy - 5], 3, 3, "$seat")
    r.poly([[-sw + 6, -P["sh"] + 6], [-sw + 10, -P["sh"] + 6], [-sw + 8, -ct + 8], [-sw + 5, -ct + 8]],
           "$body.light", stroke="none")
    r.circle(0, -hy, 6, "$lamp")
    r.ellipse(-2, -hy - 2, 2.2, 1.2, "#ffffff", rotate=-30, stroke="none", opacity=0.85)
    r.draw()
    for k in (1, 2):
        wx, wy = J[f"wheel_{k}"]
        part(r, J, f"wheel_{k}").circle(wx, wy, R, "$tyre").circle(wx, wy, R * 0.56, "$hub")
        for i in range(5):
            a = math.radians(90 + 72 * i)
            r.circle(wx + R * 0.32 * math.cos(a), wy - R * 0.32 * math.sin(a), R * 0.08, "$hub.shade",
                     stroke="none")
        r.ellipse(wx - R * 0.22, wy - R * 0.26, R * 0.16, R * 0.08, "#ffffff", rotate=-35, stroke="none",
                  opacity=0.8)
        r.draw("front").rrect(-6, -2 * R, 12, 2 * R, 3, "$tyre").draw()
    part(r, J, "lid")
    s0, s1, st = P["s0"], P["s1"], P["st"]
    r.poly(fillet([[s0, -ct + 2], [s0 + 1, -st + 2], [s0 + 6, -st], [(s0 + s1) / 2 - 4, -st + 1],
                   [(s0 + s1) / 2 + 4, -st + 4], [s1 - 4, -st + 4], [s1 + 2, -ct + 3]], [1, 2, 2, 3, 3, 3, 1], 3),
           "$seat")
    r.poly([[s0 + 6, -st + 2], [(s0 + s1) / 2 - 6, -st + 2.5], [(s0 + s1) / 2 - 8, -st + 4.5], [s0 + 6, -st + 4]],
           "$seat.light", stroke="none")
    r.draw("front").draw()
    r.draw("raised@front").rrect(-15, -hy - 36, 30, 20, 3, "$seat").draw()
    part(r, J, "saddle")


COLOURS = {
    "rounded": {"body": "#e8443a", "seat": "#5d4037", "tyre": "#575d68", "hub": "#d7dde4", "trim": "#b8c4d2",
                "lamp": "#fff3dc", "tail": "#ffb36b", "inside": "#4a4f5a", "line": "#5a1410"},
    "simple": {"body": "#e8443a", "seat": "#5d4037", "tyre": "#575d68", "hub": "#b8c4d2", "trim": "#b8c4d2",
               "lamp": "#fff3dc", "tail": "#ffb36b", "inside": "#4a4f5a", "line": "#891710"},
    "professional": {"body": "#c94a3f", "seat": "#5d4a40", "tyre": "#555a63", "hub": "#c4cad1", "trim": "#c4cad1",
                     "lamp": "#f8efdc", "tail": "#e8a04a", "inside": "#4a4f57", "line": "#501d19"},
}
VARIANTS = {
    "light_blue": {"rounded": ("#5bc6f2", "#11465a"), "simple": ("#5bc6f2", "#2a7c9c"),
                   "professional": ("#6fb3d6", "#1f4558")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_R = {"rounded": 8, "simple": 7, "professional": 6}
LOOK = {"rounded": "one soft toy hull (bulb cowl, scooped floor, tall leg shield) with fat wheels and a cowl shade",
        "simple": "cut-card blocks with small corners, a faceted fender and straight-chord shades",
        "professional": "real-ratio step-through scooter with an underside shade, gloss streaks, chrome floor "
                        "runner and spoked hubs"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Motor scooter", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.view("front", {"body": {"swap": "front"}, "wheel_1": {"swap": "front", "z": -2},
                     "wheel_2": {"swap": "front", "z": -1}, "lid": {"swap": "front", "z": -3}})
    r.state("off", {"lid": {"rotate": 0}})
    r.state("on", {"lid": {"rotate": 0}})
    r.state("open", {"lid": {"rotate": OPEN}})
    r.state("off@front", {"lid": {"swap": "front", "rotate": 0}})
    r.state("on@front", {"lid": {"swap": "front", "rotate": 0}})
    r.state("open@front", {"lid": {"swap": "raised@front", "rotate": 0}})
    r.glow((P["hx"] + 12, -P["hy"]), GLOW_R[style], GLOW[style], states=("on",), rays=0, parent="body", z=5)
    r.glow((0, -P["hy"]), GLOW_R[style] + 1, GLOW[style], states=("on",), rays=0, view="front")
    glow = next(p for p in r.data["parts"] if p["id"] == "glow")
    glow["swaps"]["front"] = {"shapes": []}
    r.data["views"]["front"]["glow"]["swap"] = "front"
    for st in ("off@front", "open@front"):
        r.data["states"][st]["glow"] = {"swap": "front"}
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"body": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} red motor scooter (step-through, side view facing right): "
                             f"{LOOK[style]}; front view (leg shield, headset with the headlamp, handlebar, fender "
                             f"over the narrow front tyre); colour variants {', '.join(VARIANTS)}. Drives with "
                             "spinning wheels; states off / on (headlamp lit and glowing) / open (the seat tips up "
                             "on its front hinge over the storage box). Drawing-less part saddle on the seat top: "
                             "attach a rider with part saddle.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "motor_scooter"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"motor_scooter-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
