#!/usr/bin/env python3
""""kick scooter" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: deck, neck, rear fender, front fork) + wheel_1 (rear axle) + wheel_2 (front axle) +
  stem (the steering column, folds back about the hinge over the front wheel) + bar (handlebar and grips, on the
  stem's top) + stand (kickstand under the deck) + deck / grip (drawing-less spots: a rider's feet, a hand);
- ``PROPS``: proportions per style (wheel radius, axles, deck line, hinge, stem and tube widths, bar width);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded chunky pills on fat toy wheels, simple straight
  cut-card bars, professional thin real-ratio tubes with spoked wheels) plus the front view;
- ``build(style)``: skeleton + drawing + metadata + front view + states (ride, parked, folded) + colour variants.

    python scripts/dev/assets/items/kick_scooter.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/kick_scooter.py --style simple --save

Vehicle template: drawn side facing right, wheels spin about their axles (drive clip); the front view draws the
head-on tyre on the body, so it never spins as a slab. Real size: a city scooter, 95 cm to the bar, 88 cm long.
Rig coords: y down, ground at y 0, x 0 under the body centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, in_px, thick  # noqa: E402

META = dict(id="kick_scooter", name="kick scooter", emoji="1F6F4", group="travel_places",
            subgroup="transport-ground", kind="vehicle", template="vehicle_wheeled", drawn="side", main="frame",
            tier=2, size_cm={"h": 95, "w": 88, "d": 45}, aliases=["push scooter", "folding scooter"],
            tags=["kick scooter", "scooter", "push scooter", "vehicle", "transport", "ride", "commute", "road"])

SKELETON = {"body": (None, 0, "body"), "wheel_1": ("body", -1, "wheel_1"), "wheel_2": ("body", -1, "wheel_2"),
            "stand": ("body", -2, None), "stem": ("body", 2, None), "bar": ("stem", 3, None),
            "deck": ("body", 1, None), "grip": ("bar", 4, None)}

# R wheel radius, tw tyre width, a1 / a2 axle x, dy deck top, dt deck thickness, d0 / d1 deck ends, hg hinge,
# top the stem's top, T tube width, FW half the bar, DW half the deck (front view), fold the folded stem's turn
PROPS = {
    "rounded": {"R": 19, "tw": 9, "a1": -46, "a2": 44, "dy": -25, "dt": 12, "d0": -33, "d1": 14, "hg": (36, -50),
                "top": (25, -125), "T": 11, "FW": 31, "DW": 14, "fold": -90, "sl": 18.5, "sd": -62},
    "simple": {"R": 17, "tw": 7, "a1": -47, "a2": 45, "dy": -22, "dt": 9, "d0": -36, "d1": 16, "hg": (37, -46),
               "top": (26, -127), "T": 8.5, "FW": 31, "DW": 12, "fold": -89, "sl": 18, "sd": -62},
    "professional": {"R": 14, "tw": 4, "a1": -48, "a2": 47, "dy": -16, "dt": 6, "d0": -40, "d1": 18,
                     "hg": (40, -38), "top": (28, -128), "T": 5.6, "FW": 31, "DW": 10, "fold": -88, "sl": 13.8,
                     "sd": -58},
}


def lerp(a, b, k):
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)


def joints(P):
    R, top = P["R"], P["top"]
    return {"body": (0, -R), "wheel_1": (P["a1"], -R), "wheel_2": (P["a2"], -R), "stem": P["hg"], "bar": top,
            "stand": (-8, P["dy"] + P["dt"] / 2), "deck": (-8, P["dy"]), "grip": (top[0] - 8, top[1] + 1)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arc(cx, cy, rad, a0, a1, n=12):
    """Points on a circle, degrees clockwise from the right (y down)."""
    return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def spots(r, J):
    for pid in ("deck", "grip"):
        part(r, J, pid)


def draw_rounded(r, J, P):
    R, T, h = P["R"], P["T"], P["T"] / 2
    w1, w2, hg, top = J["wheel_1"], J["wheel_2"], P["hg"], P["top"]
    dy, dt, FW, DW = P["dy"], P["dt"], P["FW"], P["DW"]
    mid = dy + dt / 2
    part(r, J, "body")
    r.poly(even(thick(arc(*w1, R + 1, 200, 318), 8, cap="round"), 2), "$frame", smooth=True)
    r.capsule((P["d0"], mid), (P["d1"], mid), dt / 2, fill="$frame")
    r.capsule((P["d1"], mid), (hg[0] - 1, hg[1] + 3), h, fill="$frame")
    r.capsule(hg, w2, h, fill="$frame")
    r.circle(*hg, h + 2.5, "$frame")
    r.capsule((P["d0"] + 3, dy + 3), (P["d1"] - 3, dy + 3), 2.4, fill="$grip", stroke="none")
    r.circle(*w2, 3.6, "$metal", stroke="none")
    r.draw("front")
    r.rrect(-DW, dy, 2 * DW, dt, dt / 2, "$frame")
    r.rrect(-13.5, hg[1], 27, -R + 4 - hg[1], 8, "$frame")
    r.capsule((0, -2 * R + 7), (0, -7), 7, fill="$tyre")
    r.draw()
    for pid, (wx, wy) in (("wheel_1", w1), ("wheel_2", w2)):
        part(r, J, pid)
        r.circle(wx, wy, R, "$tyre")
        r.circle(wx, wy, R - P["tw"], "$metal", stroke="none")
        for a in (30, 150, 270):
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            r.circle(wx + c * 6, wy + s * 6, 1.9, "$tyre", stroke="none")
        r.draw("front").draw()
    part(r, J, "stand")
    sx, sy = J["stand"]
    r.capsule((sx, sy), (sx - P["sl"], sy), 2.8, fill="$metal")
    r.draw("front").draw()
    r.draw("down@front").capsule((DW - 5, sy), (DW + 3, -3), 2.8, fill="$metal").draw()
    part(r, J, "stem")
    r.capsule(hg, top, h * 0.8, fill="$metal")
    r.capsule(hg, lerp(hg, top, 0.52), h, fill="$frame")
    r.draw("front")
    r.capsule((0, hg[1]), (0, top[1]), h * 0.8, fill="$metal")
    r.capsule((0, hg[1]), (0, hg[1] + (top[1] - hg[1]) * 0.52), h, fill="$frame")
    r.draw()
    part(r, J, "bar")
    r.capsule((top[0] + 2, top[1]), (top[0] - 15, top[1] + 3), 6, fill="$grip")
    r.draw("front")
    r.capsule((-FW + 7, top[1]), (FW - 7, top[1]), h * 0.8, fill="$metal")
    for s in (-1, 1):
        r.capsule((s * (FW - 5), top[1]), (s * (FW - 14), top[1]), 6, fill="$grip")
    r.draw()
    spots(r, J)


def draw_simple(r, J, P):
    R, T = P["R"], P["T"]
    w1, w2, hg, top = J["wheel_1"], J["wheel_2"], P["hg"], P["top"]
    dy, dt, FW, DW, d0, d1 = P["dy"], P["dt"], P["FW"], P["DW"], P["d0"], P["d1"]
    part(r, J, "body")
    r.poly(thick([(w1[0] - R - 1, w1[1] - 7), (w1[0] - 9, w1[1] - R - 2), (w1[0] + 9, w1[1] - R - 2),
                  (d0 + 6, dy + 4)], 6, join="mitre", cap="butt"), "$frame")
    r.poly(fillet([[d0, dy], [d1 - 1, dy], [hg[0] - 6, hg[1] - 2], [hg[0] + 1, hg[1] + 6], [d1 + 4, dy + dt],
                   [d0, dy + dt]], [1.2, 0.8, 1, 1, 1.2, 1.2], 3), "$frame")
    r.poly(thick([lerp(hg, w2, -0.12), (w2[0], w2[1] + 3)], T, cap="butt"), "$frame")
    r.poly([[hg[0] - 6.5, hg[1] - 6], [hg[0] + 5.5, hg[1] - 7.5], [hg[0] + 7, hg[1] + 5], [hg[0] - 5, hg[1] + 6.5]],
           "$frame")
    r.rect(d0 + 1, dy + 0.8, d1 - d0 - 3, 3.6, "$grip", stroke="none")
    r.poly([[d0 + 1, dy + dt - 4], [d1 + 6, dy + dt - 4], [d1 + 4, dy + dt - 0.6], [d0 + 1, dy + dt - 0.6]],
           "$frame.shade", stroke="none")
    r.circle(*w2, 3.3, "$metal", stroke="none")
    r.draw("front")
    r.rect(-DW, dy, 2 * DW, dt, "$frame", r=1.2)
    r.poly(fillet([[-11.5, hg[1] - 6], [11.5, hg[1] - 6], [12, -R + 4], [-12, -R + 4]], 1.5, 3), "$frame")
    r.poly([[4, hg[1] - 5.2], [10.7, hg[1] - 5.2], [11.2, -R + 3.2], [4, -R + 3.2]], "$frame.shade", stroke="none")
    r.rrect(-6, -2 * R, 12, 2 * R, 1.8, "$tyre")
    r.rect(1.5, -2 * R + 1, 4, 2 * R - 2, "$tyre.shade", stroke="none")
    r.draw()
    for pid, (wx, wy) in (("wheel_1", w1), ("wheel_2", w2)):
        part(r, J, pid)
        r.circle(wx, wy, R, "$tyre")
        r.circle(wx, wy, R - P["tw"], "$metal", stroke="none")
        r.poly([[wx + 5.5 * math.cos(math.radians(a)), wy + 5.5 * math.sin(math.radians(a))]
                for a in (-90, 30, 150)], "$tyre", stroke="none")
        r.draw("front").draw()
    part(r, J, "stand")
    sx, sy = J["stand"]
    r.poly(thick([(sx + 2, sy), (sx - P["sl"], sy)], 5, cap="butt"), "$metal")
    r.draw("front").draw()
    r.draw("down@front").poly(thick([(DW - 5, sy), (DW + 4, -0.8)], 5, cap="butt"), "$metal").draw()
    part(r, J, "stem")
    r.poly(thick([hg, top], T * 0.72, cap="butt"), "$metal")
    r.poly(thick([lerp(hg, top, -0.03), lerp(hg, top, 0.52)], T, cap="butt"), "$frame")
    a, b = lerp(hg, top, 0.02), lerp(hg, top, 0.5)
    r.poly([[a[0] + 0.4, a[1]], [a[0] + T * 0.42, a[1]], [b[0] + T * 0.42, b[1]], [b[0] + 0.4, b[1]]],
           "$frame.shade", stroke="none")
    r.draw("front")
    y1 = hg[1] + (top[1] - hg[1]) * 0.52
    r.rect(-T * 0.36, top[1], T * 0.72, hg[1] - top[1], "$metal")
    r.rect(-T / 2, y1, T, hg[1] - y1 + 2, "$frame", r=0.8)
    r.rect(0.4, y1 + 1, T * 0.42, hg[1] - y1, "$frame.shade", stroke="none")
    r.draw()
    part(r, J, "bar")
    tx, ty = top
    r.poly(fillet([[tx + 7, ty - 5], [tx + 8, ty + 4], [tx - 17, ty + 7], [tx - 18, ty - 2]], 1.2, 3), "$grip")
    r.draw("front")
    r.rect(-FW + 8, ty - 3, 2 * FW - 16, 6, "$metal")
    for s in (-1, 1):
        r.rect(-FW if s < 0 else FW - 16, ty - 4.8, 16, 9.6, "$grip", r=1.2)
    r.draw()
    spots(r, J)


def draw_professional(r, J, P):
    R, T = P["R"], P["T"]
    w1, w2, hg, top = J["wheel_1"], J["wheel_2"], P["hg"], P["top"]
    dy, dt, FW, DW, d0, d1 = P["dy"], P["dt"], P["FW"], P["DW"], P["d0"], P["d1"]
    part(r, J, "body")
    r.poly(even(thick(arc(*w1, R + 2.5, 205, 325), 3.4, cap="round"), 2), "$frame")
    r.poly(thick([(w1[0], w1[1]), (d0 + 6, dy + dt / 2)], 4, cap="round"), "$frame")
    r.poly(fillet([[d0, dy], [d1, dy], [hg[0] - 5, hg[1] - 2], [hg[0] - 1, hg[1] + 5], [d1 + 4, dy + dt],
                   [d0 + 2, dy + dt]], [1.5, 5, 1, 1, 6, 2], 5), "$frame")
    r.poly(thick([lerp(hg, w2, -0.1), w2], T, cap="round"), "$frame")
    r.poly(fillet([[hg[0] - 5, hg[1] - 5], [hg[0] + 3.6, hg[1] - 6], [hg[0] + 5, hg[1] + 4],
                   [hg[0] - 3.6, hg[1] + 5]], 1.5, 3), "$frame")
    r.rect(d0 + 1.5, dy - 0.6, d1 - d0 - 3, 2.4, "$grip", r=0.6, stroke="none")
    r.poly([[d0 + 2, dy + dt - 2], [d1 + 4, dy + dt - 2], [d1 + 3, dy + dt - 0.4], [d0 + 3, dy + dt - 0.4]],
           "$frame.shade", stroke="none")
    r.circle(*w2, 2.8, "$metal")
    r.circle(*w1, 2.8, "$metal")
    r.draw("front")
    r.rect(-DW, dy, 2 * DW, dt, "$frame", r=1.5)
    r.rrect(-3.2, -2 * R, 6.4, 2 * R, 3, "$tyre")
    r.poly(fillet([[-7, hg[1] + 4], [7, hg[1] + 4], [7, -R + 3], [4, -R + 3], [4, hg[1] + 8.4], [-4, hg[1] + 8.4],
                   [-4, -R + 3], [-7, -R + 3]], [2.5, 2.5, 1, 1, 1, 1, 1, 1], 4), "$frame")
    r.rect(-4.4, hg[1] - 6, 8.8, 11, "$frame", r=1.5)
    r.rect(4.9, hg[1] + 7, 1.7, -R - hg[1] - 5, "$frame.shade", stroke="none")
    r.draw()
    for pid, (wx, wy) in (("wheel_1", w1), ("wheel_2", w2)):
        part(r, J, pid)
        r.circle(wx, wy, R, "$tyre")
        r.circle(wx, wy, R - P["tw"], "$metal", stroke="none")
        ri = R - P["tw"] - 1.8
        for a in range(0, 360, 72):
            r.poly([*arc(wx, wy, ri, a + 14, a + 58, 6), *arc(wx, wy, 4.4, a + 50, a + 22, 3)], "$metal.shade",
                   stroke="none")
        r.draw("front").draw()
    part(r, J, "stand")
    sx, sy = J["stand"]
    r.poly(thick([(sx, sy), (sx - P["sl"], sy)], 2.6, cap="round"), "$metal")
    r.draw("front").draw()
    r.draw("down@front").poly(thick([(DW - 4, sy), (DW + 3, -1.3)], 2.6, cap="round"), "$metal").draw()
    part(r, J, "stem")
    cut = lerp(hg, top, 0.52)
    r.poly(thick([hg, top], T * 0.68, cap="butt"), "$metal")
    r.poly(thick([hg, cut], T, cap="butt"), "$frame")
    r.poly(thick([lerp(hg, top, 0.49), lerp(hg, top, 0.56)], T * 1.35, cap="butt"), "$grip")
    a, b = lerp(hg, top, 0.05), lerp(hg, top, 0.47)
    r.poly([[a[0] + T * 0.12, a[1]], [a[0] + T * 0.45, a[1]], [b[0] + T * 0.45, b[1]], [b[0] + T * 0.12, b[1]]],
           "$frame.shade", stroke="none")
    a, b = lerp(hg, top, 0.16), lerp(hg, top, 0.44)
    r.poly(thick([(a[0] - T * 0.22, a[1]), (b[0] - T * 0.22, b[1])], 1.4, cap="round"), "$frame.light",
           stroke="none")
    r.circle(*hg, 1.7, "$metal", stroke="none")
    r.draw("front")
    dyh = top[1] - hg[1]
    r.rect(-T * 0.34, top[1], T * 0.68, -dyh, "$metal")
    r.rect(-T / 2, hg[1] + dyh * 0.52, T, -dyh * 0.52, "$frame")
    r.rect(-T * 0.68, hg[1] + dyh * 0.56, T * 1.36, -dyh * 0.07, "$grip", r=0.8)
    r.rect(T * 0.12, hg[1] + dyh * 0.47, T * 0.33, -dyh * 0.42, "$frame.shade", stroke="none")
    r.rect(-T * 0.35, hg[1] + dyh * 0.44, 1.4, -dyh * 0.28, "$frame.light", r=0.7, stroke="none")
    r.draw()
    part(r, J, "bar")
    tx, ty = top
    r.poly(thick([(tx + 1, ty + 4), (tx - 0.5, ty - 1)], T * 1.2, cap="butt"), "$metal")
    r.poly(even(fillet([[tx + 4.5, ty - 3.6], [tx + 5, ty + 2.6], [tx - 13, ty + 4.6], [tx - 13.6, ty - 1.4]],
                       2.4, 4), 2), "$grip", smooth=True)
    r.poly(thick([(tx + 1, ty - 1.5), (tx - 9, ty - 0.3)], 1.3, cap="round"), "$grip.light", stroke="none")
    r.draw("front")
    r.rect(-FW + 9, ty - 2, 2 * FW - 18, 4, "$metal")
    r.rect(-3.6, ty - 3.2, 7.2, 7, "$metal", r=1.2)
    for s in (-1, 1):
        x0 = -FW if s < 0 else FW - 14
        r.rect(x0, ty - 3.2, 14, 6.4, "$grip", r=2)
        r.rect(x0 + 2.5, ty - 2, 8, 1.4, "$grip.light", r=0.7, stroke="none")
    r.draw()
    spots(r, J)


COLOURS = {
    "rounded": {"frame": "#e8443a", "tyre": "#575d68", "metal": "#d7dde4", "grip": "#5d636e", "line": "#5a1410"},
    "simple": {"frame": "#e8443a", "tyre": "#575d68", "metal": "#b8c4d2", "grip": "#5d636e", "line": "#891710"},
    "professional": {"frame": "#c94a3f", "tyre": "#555a63", "metal": "#c4cad1", "grip": "#555a63",
                     "line": "#501d19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2e7a38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "pink": {"rounded": ("#ff8fa3", "#6b1f33"), "simple": ("#ff8fa3", "#a3304c"),
             "professional": ("#d9788c", "#572a35")},
    "black": {"rounded": ("#3a3f49", "#1b1e23"), "simple": ("#3a3f49", "#22252a"),
              "professional": ("#3a3f49", "#1b1e23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky pill deck and stem on fat toy wheels",
        "simple": "straight cut-card deck, wedge neck and square stem",
        "professional": "slim deck, clamp hinge and thin real-ratio stem on spoked wheels"}
FLAT = 0.1


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Kick scooter", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.mark("deck", use="stand").mark("grip", use="hold")
    r.view("front", {p: {"swap": "front"} for p in ("body", "wheel_1", "wheel_2", "stand", "stem", "bar")})
    drop = (P["hg"][1] - P["top"][1]) * (1 - FLAT)
    for name, stand, stem in (("ride", 0, 0), ("parked", P["sd"], 0), ("folded", 0, P["fold"])):
        r.state(name, {"stand": {"rotate": stand}, "stem": {"rotate": stem, "scale_y": 1}, "bar": {"y": 0}})
        r.state(f"{name}@front", {
            "stand": {"swap": "down@front" if stand else "front", "rotate": 0},
            "stem": {"swap": "front", "rotate": 0, "scale_y": FLAT if stem else 1},
            "bar": {"swap": "front", "y": in_px(drop) if stem else 0}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        # the black frame needs lighter rubber, or frame, tyres and outline merge
        rubber = {"tyre": "#8a929e", "grip": "#8a929e"} if name == "black" else {}
        r.variant("colour", name, colours={"frame": fill, "line": ink, **rubber})
    r.data["description"] = (f"{style.capitalize()} red kick scooter, side view facing right: {LOOK[style]}; front "
                             f"view (head-on tyre in its fork, tall stem, wide bar with grips); colour variants "
                             f"{', '.join(VARIANTS)}. States ride / parked (kickstand down) / folded (the stem "
                             "lies back over the deck); drives with its wheels turning. Spots: deck (a rider "
                             "stands on it: attach with part deck), grip (a hand on the bar).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "kick_scooter"),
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
        sheet.save(os.path.join(a.out, f"kick_scooter-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
