#!/usr/bin/env python3
""""small airplane" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot on the ground under the main wheel: fuselage + cabin hump) + fin + wing (near low
  wing) + wing_l (far wing over the fuselage, shade) + stab / stab_l (near / far tailplane) + gear_nose / gear_main
  (fixed legs) + wheel_1 / wheel_2 (the drive clip turns them) + propeller (blades at rest, a pale disc when it
  runs) + rotor (the sweeping blade in the disc, drawn only when it runs: the rotor clip turns it) + spinner (hub
  cone in front) + seat (drawing-less spot in the cabin: attach a pilot), the same in every style;
- ``PROPS``: proportions per style (fuselage outline, wings, fin, propeller, wheels);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (parked, taxi, take-off, flying, landing) + variants.

    python scripts/dev/assets/items/small_airplane.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/small_airplane.py --style simple --save

Low-wing propeller plane with fixed wheels, drawn side, facing right; the wheels stand on y 0. The propeller is
seen edge-on: the rotor blade is drawn lying along x (the axis the rotor clip shortens) and the running states turn
it upright, so the clip sweeps it up and down inside the disc. Rig coords: y down; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, _shape_pts, chord_split, clip, even, fillet, in_px, soft, spline,  # noqa: E402
                        split_pieces)

META = dict(id="small_airplane", name="small airplane", emoji="1F6E9 FE0F", group="travel_places",
            subgroup="transport-air", kind="vehicle", template="object_rigid", drawn="side", main="hull", tier=2,
            tags=["small airplane", "light aircraft", "propeller plane", "plane", "aircraft", "propeller", "airborne",
                  "flying", "flight", "travel", "transport"],
            aliases=["small aeroplane", "light aircraft", "propeller plane", "prop plane", "private plane",
                     "sport plane"])

SKELETON = {"body": (None, 2, "body"), "wing_l": ("body", -3, None), "stab_l": ("body", -2, None),
            "fin": ("body", 1, None), "gear_nose": ("body", -1, None), "wheel_1": ("gear_nose", 0, None),
            "gear_main": ("body", -1, None), "wheel_2": ("gear_main", 0, None), "stab": ("body", 3, None),
            "wing": ("body", 4, None), "propeller": ("body", 5, None), "rotor": ("body", 5, None),
            "spinner": ("body", 6, None),
            "seat": ("body", 3, None)}

# rig px, ground y 0. hull = corner points tail top -> spine -> cabin -> cowling -> nose -> belly -> tail bottom;
# w / s = near wing / tailplane (root lead x, root trail x, root y, tip lead x, tip trail x, tip y); wf / sf = far
# ones (root lead x, root trail x, root y, tip lead x, tip trail x, tip y); fin likewise; hub = propeller centre,
# R blade length, bw blade half width; sp = spinner (length, half height); gn / gm wheel x, rn / rm radius
PROPS = {
    "rounded": {"hull": [(-128, -76), (-52, -86), (-28, -116), (30, -116), (56, -86), (96, -84), (110, -62),
                         (96, -36), (-20, -34), (-128, -58)],
                "w": (42, -18, -48, -34, -74, -25), "wf": (30, -14, -108, -14, -46, -140),
                "s": (-88, -124, -66, -128, -156, -48), "sf": (-88, -118, -78, -118, -140, -98),
                "fin": (-82, -128, -76, -122, -152, -136), "hub": (112, -62), "R": 44, "bw": 6, "sp": (17, 11),
                "gn": 74, "gm": -4, "rn": 14, "rm": 15, "gw": 8, "win": (-100, -76), "seat": (4, -70)},
    "simple": {"hull": [(-140, -70), (-46, -78), (-22, -104), (26, -104), (54, -76), (104, -72), (112, -62),
                        (112, -46), (100, -34), (-24, -32), (-140, -58)],
               "w": (42, -18, -43, -40, -74, -22), "wf": (28, -14, -98, -20, -48, -122),
               "s": (-98, -132, -62, -140, -166, -46), "sf": (-98, -128, -72, -126, -146, -90),
               "fin": (-92, -138, -68, -134, -160, -121), "hub": (113, -55), "R": 40, "bw": 5, "sp": (15, 9),
               "gn": 78, "gm": -4, "rn": 11.5, "rm": 12.5, "gw": 9, "win": (-94, -71), "seat": (2, -64)},
    "professional": {"hull": [(-150, -62), (-52, -70), (-20, -92), (4, -95), (28, -90), (56, -69), (104, -63),
                              (113, -56), (113, -44), (100, -33), (40, -28), (-26, -28), (-90, -42),
                              (-150, -54)],
                     "w": (42, -18, -37, -52, -80, -20), "wf": (28, -14, -88, -26, -48, -109),
                     "s": (-108, -140, -57, -152, -174, -46), "sf": (-108, -136, -64, -138, -154, -77),
                     "fin": (-98, -146, -60, -144, -166, -113), "hub": (114, -50), "R": 36, "bw": 3.2,
                     "sp": (15, 7), "gn": 82, "gm": -4, "rn": 8.5, "rm": 9.5, "gw": 4, "win": (-86, -66),
                     "seat": (0, -56)},
}
CM_PER_PX = 2.7
EDGE_ON = 90
TAKE_OFF = -10
LANDING = -4


def joints(P):
    mid = lambda a, b: (a + b) / 2  # noqa: E731
    return {"body": (P["gm"], 0.0), "wing_l": (mid(*P["wf"][:2]), P["wf"][2]), "stab_l": (P["sf"][0], P["sf"][2]),
            "fin": (mid(*P["fin"][:2]), P["fin"][2]), "gear_nose": (P["gn"], -42), "wheel_1": (P["gn"], -P["rn"]),
            "gear_main": (P["gm"], -38), "wheel_2": (P["gm"], -P["rm"]), "stab": (P["s"][0], P["s"][2]),
            "wing": (mid(*P["w"][:2]), P["w"][2]), "propeller": P["hub"], "rotor": P["hub"],
            "spinner": P["hub"], "seat": P["seat"]}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def blade_shape(spec, root=4):
    """A wing / tailplane / fin as a quad; ``root`` px tucked into the body for the upright and far ones."""
    a, b, y, c, d, ty = spec
    s = 1 if y > ty else 0
    return [(a, y + s * root), (c, ty), (d, ty), (b, y + s * root)]


def cabin_band(P, top, bot, inset):
    """Where the cabin hump's slopes stand at heights ``top`` and ``bot``, ``inset`` px inside: (x left top, x left
    bottom, x right top, x right bottom)."""
    h = P["hull"]
    i = min(range(len(h)), key=lambda k: (h[k][1], h[k][0]))
    lo, hi = h[1], h[2]
    ro, ri = next((h[k + 1], h[k]) for k in range(i, len(h)) if h[k + 1][0] > 50)
    at = lambda p, q, y: p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1])  # noqa: E731
    return (at(lo, hi, top) + inset, at(lo, hi, bot) + inset, at(ro, ri, top) - inset, at(ro, ri, bot) - inset)


def propeller(r, J, P, blade, disc, smooth=False):
    """``blade(x, y, R)`` = outline points of both blades lying along x; ``disc`` = (half width, corner
    count) of the edge-on disc."""
    (x, y), R = J["propeller"], P["R"]
    lying = blade(x, y, R)
    part(r, J, "propeller").poly([(x - (b - y), y + (a - x)) for a, b in lying], "$blade",
                                    smooth=smooth)
    half, n = disc
    r.draw("disc").poly([(x + half * math.sin(math.tau * k / n), y - (R + 2) * math.cos(math.tau * k / n))
                         for k in range(n)], "$blur", opacity=0.6, stroke="none", smooth=smooth)
    r.draw()
    part(r, J, "rotor")
    for name, alpha in (("fast", 0.45), ("slow", 0.95)):
        r.draw(name).poly(lying, "$blade", opacity=alpha, stroke="none", smooth=smooth)
    r.draw()


def wheels(r, J, P, style):
    for g, w, rad in (("gear_nose", "wheel_1", P["rn"]), ("gear_main", "wheel_2", P["rm"])):
        (gx, gy), (wx, wy), h = J[g], J[w], P["gw"] / 2
        part(r, J, g)
        if style == "rounded":
            r.capsule((gx, gy), (wx, wy), h, h, "$metal")
        else:
            r.poly([(gx - h, gy), (gx + h, gy), (wx + h, wy), (wx - h, wy)], "$metal")
        part(r, J, w)
        r.circle(wx, wy, rad, "$tyre")
        r.circle(wx, wy, rad * 0.45, "$metal", stroke="none")


def draw_rounded(r, J, P):
    part(r, J, "body")
    hull = soft(P["hull"], 22, 56)
    r.poly(hull, "$hull", smooth=True)
    for pc in split_pieces(clip(hull, [(-140, -48), (120, -44), (120, -20), (-140, -20)])):
        r.poly(pc, "$hull.shade", stroke="none")
    for pc in split_pieces(clip(hull, [(-118, -68), (104, -68), (104, -57), (-118, -57)])):
        r.poly(pc, "$trim", stroke="none")
    top, bot = P["win"]
    lt, lb, rt, rb = cabin_band(P, top - 4, bot, 11)
    r.poly(even(fillet([(lt, top - 4), (-2, top - 4), (-2, bot), (lb, bot)], 7), 3), "$glass", smooth=True,
           stroke="none")
    r.poly(even(fillet([(8, top - 4), (rt, top - 4), (rb, bot), (8, bot)], 7), 3), "$glass", smooth=True,
           stroke="none")
    part(r, J, "wing_l").poly(soft(blade_shape(P["wf"], 10), 12, 24), "$wing.shade", smooth=True)
    part(r, J, "stab_l").poly(soft(blade_shape(P["sf"], 8), 9, 20), "$wing.shade", smooth=True)
    part(r, J, "fin").poly(soft(blade_shape(P["fin"], 8), 13, 26), "$wing", smooth=True)
    wheels(r, J, P, "rounded")
    part(r, J, "stab").poly(soft(blade_shape(P["s"]), 9, 20), "$wing", smooth=True)
    part(r, J, "wing").poly(soft(blade_shape(P["w"]), 11, 28), "$wing", smooth=True)
    x, y = J["propeller"]
    w = P["bw"]
    propeller(r, J, P, lambda x, y, R: soft([(x - R, y - w), (x - 8, y - w * 0.8), (x + 8, y - w * 0.8), (x + R, y - w),
                                             (x + R, y + w), (x + 8, y + w * 0.8), (x - 8, y + w * 0.8),
                                             (x - R, y + w)], w * 0.95, 36), (9, 28),
              smooth=True)
    L, h = P["sp"]
    part(r, J, "spinner").poly(soft([(x - 5, y - h), (x + L * 0.4, y - h * 0.9), (x + L, y), (x + L * 0.4, y + h * 0.9),
                                     (x - 5, y + h)], 5, 22), "$wing", smooth=True)
    part(r, J, "seat")


def draw_simple(r, J, P):
    part(r, J, "body")
    hull = fillet(P["hull"], 4, 2)
    r.poly(hull, "$hull")
    for pc in split_pieces(clip(hull, [(-128, -62), (106, -60), (106, -51), (-128, -53)])):
        r.poly(pc, "$trim", stroke="none")
    for pc in split_pieces(clip(hull, [(-145, -46), (118, -48), (118, -20), (-145, -20)])):
        r.poly(pc, "$hull.shade", stroke="none")
    top, bot = P["win"]
    lt, lb, rt, rb = cabin_band(P, top, bot, 9)
    r.poly(fillet([(lt, top), (-4, top), (-4, bot), (lb, bot)], 2, 2), "$glass", stroke="none")
    r.poly(fillet([(5, top), (rt, top), (rb, bot), (5, bot)], 2, 2), "$glass", stroke="none")
    part(r, J, "wing_l").poly(fillet(blade_shape(P["wf"], 10), 3, 2), "$wing.shade")
    part(r, J, "stab_l").poly(fillet(blade_shape(P["sf"], 8), 2.5, 2), "$wing.shade")
    fin = fillet(blade_shape(P["fin"], 8), 3, 2)
    part(r, J, "fin").poly(fin, "$wing")
    fr0, fr1, fy, f0, f1, ft = P["fin"]
    _, dark = chord_split(fin, (f1 - 4, ft + 4), (fr0 + 6, fy + 10), least=4)
    if dark:
        r.poly(dark, "$wing.shade", stroke="none")
    wheels(r, J, P, "simple")
    part(r, J, "stab").poly(fillet(blade_shape(P["s"]), 2.5, 2), "$wing")
    a, b, y, c, d, ty = P["w"]
    wing = fillet(blade_shape(P["w"]), 3, 2)
    part(r, J, "wing").poly(wing, "$wing")
    r.poly([(b + 1, y + 1), (b + 16, y + 1), (d + 13, ty - 1), (d + 3, ty - 1)], "$wing.shade", stroke="none")
    x, y = J["propeller"]
    w = P["bw"]
    propeller(r, J, P, lambda x, y, R: [(x - R, y - w), (x - R, y + w), (x - 6, y + w * 0.7), (x + 6, y + w * 0.7),
                                        (x + R, y + w), (x + R, y - w), (x + 6, y - w * 0.7), (x - 6, y - w * 0.7)],
              (8, 8))
    L, h = P["sp"]
    part(r, J, "spinner").poly(fillet([(x - 5, y - h), (x + 2, y - h), (x + L, y - 2.5), (x + L, y + 2.5),
                                       (x + 2, y + h), (x - 5, y + h)], 1.5, 2), "$wing")
    part(r, J, "seat")


def draw_professional(r, J, P):
    part(r, J, "body")
    hull = even(fillet(P["hull"], [4, 16, 12, 14, 12, 14, 8, 5, 5, 10, 14, 14, 20, 3], 6), 2.5)
    r.poly(hull, "$hull", smooth=True)
    for pc in split_pieces(clip(hull, [(-155, -46), (118, -41), (118, -20), (-155, -20)])):
        r.poly(pc, "$hull.shade", stroke="none")
    for pc in split_pieces(clip(hull, [(-136, -57.5), (106, -52), (106, -46.5), (-136, -53.5)])):
        r.poly(pc, "$trim")
    top, bot = P["win"]
    lt, lb, rt, rb = cabin_band(P, top, bot, 8)
    r.poly(fillet([(lt + 4, top + 1), (-10, top), (-10, bot), (lb + 2, bot)], [5, 2, 2, 4], 3), "$glass")
    r.poly(fillet([(-5, top), (20, top), (20, bot), (-5, bot)], 2.5, 3), "$glass")
    r.poly(fillet([(25, top + 0.5), (rt + 2, top + 2), (rb + 2, bot), (25, bot)], [2, 3, 3, 2], 3), "$glass")
    r.poly([(1, top + 3), (6, top + 3), (0, bot - 4), (-2, bot - 4), (-2, top + 10)], "#ffffff", opacity=0.8,
           stroke="none")
    r.poly(fillet([(64, -64.5), (98, -60.5), (99, -57.5), (64, -61)], 1.4, 3), "$hull.light", stroke="none")
    part(r, J, "wing_l").poly(fillet(blade_shape(P["wf"], 10), 3, 4), "$wing.shade")
    part(r, J, "stab_l").poly(fillet(blade_shape(P["sf"], 6), 2.5, 4), "$wing.shade")
    fr0, fr1, fy, f0, f1, ft = P["fin"]
    part(r, J, "fin").poly(fillet([(fr0 + 18, fy - 6), (fr0 - 8, fy - 12), (f0, ft), (f1, ft), (fr1 - 2, fy + 5),
                                   (fr0 + 10, fy + 5)], [2, 8, 4, 3, 0, 0], 4), "$wing")
    r.poly([(f1 + 8, ft + 3), (f1 + 1.5, ft + 3), (fr1 - 0.5, fy), (fr1 + 9, fy)], "$wing.shade", stroke="none")
    wheels(r, J, P, "professional")
    part(r, J, "stab").poly(fillet(blade_shape(P["s"]), 2.5, 4), "$wing")
    a, b, y, c, d, ty = P["w"]
    part(r, J, "wing").poly(fillet(blade_shape(P["w"]), [3, 4, 3, 2], 4), "$wing")
    r.poly([(b + 1, y + 0.8), (b + 12, y + 0.8), (d + 9, ty - 1), (d + 3, ty - 1)], "$wing.shade", stroke="none")
    r.poly([(a - 10, y + 2), (a - 15, y + 2), (c + 1, ty - 3), (c + 5, ty - 3)], "$wing.light", stroke="none")
    x, y = J["propeller"]
    w = P["bw"]
    propeller(r, J, P, lambda x, y, R: spline(
        [(x - R, y - 1), (x - R * 0.7, y - w), (x - 6, y - w * 0.5), (x + 6, y - w * 0.5), (x + R * 0.7, y - w),
         (x + R, y - 1), (x + R, y + 1), (x + R * 0.7, y + w), (x + 6, y + w * 0.5), (x - 6, y + w * 0.5),
         (x - R * 0.7, y + w), (x - R, y + 1)], per=4, closed=True), (5, 32))
    L, h = P["sp"]
    part(r, J, "spinner").poly(spline([(x - 3, y - h), (x + 3, y - h), (x + L * 0.75, y - h * 0.45), (x + L, y),
                                       (x + L * 0.75, y + h * 0.45), (x + 3, y + h), (x - 3, y + h)], per=5,
                                      closed=True), "$wing")
    part(r, J, "seat")


COLOURS = {
    "rounded": {"hull": "#ffd23f", "wing": "#e8443a", "trim": "#fff3dc", "glass": "#bfe3ff", "tyre": "#5a5f68",
                "metal": "#9aa3ad", "blade": "#6b7380", "blur": "#c9d2dc", "line": "#5a3f10"},
    "simple": {"hull": "#ffd23f", "wing": "#e8443a", "trim": "#fff3dc", "glass": "#bfe3ff", "tyre": "#5a5f68",
               "metal": "#9aa3ad", "blade": "#6b7380", "blur": "#c9d2dc", "line": "#8c6512"},
    "professional": {"hull": "#e2b843", "wing": "#c94a3f", "trim": "#f8efdc", "glass": "#b9d6ee",
                     "tyre": "#5a5f68", "metal": "#9b9ea3", "blade": "#6b7380", "blur": "#c4cad1",
                     "line": "#5a4518"},
}
# hull, wing, trim, line
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#ffd23f", "#fff3dc", "#143468"),
             "simple": ("#3d8bff", "#ffd23f", "#fff3dc", "#25549a"),
             "professional": ("#3a7cc4", "#e2b843", "#f8efdc", "#173250")},
    "red": {"rounded": ("#e8443a", "#fff3dc", "#fff3dc", "#5a1410"),
            "simple": ("#e8443a", "#fff3dc", "#fff3dc", "#8e2a22"),
            "professional": ("#c94a3f", "#f8efdc", "#f8efdc", "#521e19")},
    "white": {"rounded": ("#f4f6f8", "#3d8bff", "#3d8bff", "#2f3a48"),
              "simple": ("#f4f6f8", "#3d8bff", "#3d8bff", "#5f6672"),
              "professional": ("#eef0f2", "#3a7cc4", "#3a7cc4", "#4a4f57")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "short fat toy plane with a bubble cabin, round-tipped wings and big wheels",
        "simple": "straight-sided cut-card plane with an angular cabin, block wings and one hard shade",
        "professional": "real-ratio light aircraft with framed cabin windows, engine cowling, tapered wings, slim "
                        "propeller, underside shade and gloss streaks"}


def _rot(pts, c, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(c[0] + (x - c[0]) * ca - (y - c[1]) * sa, c[1] + (x - c[0]) * sa + (y - c[1]) * ca) for x, y in pts]


def _points(r):
    return [q for p in r.data["parts"] for q in _shape_pts(p.get("shapes") or [])]


def _lift(r, pitch):
    """The root y that keeps the lowest point on y 0 with the plane pitched by ``pitch``."""
    return -max(y for _, y in _rot(_points(r), r.data["parts"][0]["joint"], pitch))


def _rig(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Small airplane", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    r.view("side", {})
    r.ground()
    return r


def _size():
    """size_cm from the simple drawing's box (the middle style), at CM_PER_PX."""
    pts = _points(_rig("simple"))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"h": round((max(ys) - min(ys)) * CM_PER_PX), "w": round((max(xs) - min(xs)) * CM_PER_PX)}


def build(style: str) -> Rig:
    r = _rig(style)
    r.asset(size_cm=_size())
    for name, pitch, prop in (("parked", 0, "plain"), ("flying", 0, "fast"), ("taxi", 0, "slow"),
                              ("take-off", TAKE_OFF, "fast"), ("landing", LANDING, "slow")):
        r.state(name, {"body": {"rotate": pitch, "y": in_px(round(_lift(r, pitch), 2)) if pitch else 0},
                       "propeller": {"swap": "plain" if prop == "plain" else "disc"},
                       "rotor": {"rotate": EDGE_ON, "swap": prop}})
    for name, per in VARIANTS.items():
        hull, wing, trim, ink = per[style]
        r.variant("colour", name, colours={"hull": hull, "wing": wing, "trim": trim, "line": ink})
    r.data["description"] = (f"{style.capitalize()} small propeller airplane, side view facing right: {LOOK[style]}; "
                             f"yellow body with red wings and tail, colour variants {', '.join(VARIANTS)}. States: "
                             "parked (rest, propeller still), flying (level, propeller a pale spinning disc), "
                             "taxi (level, propeller turning slowly), take-off (nose up 10 "
                             "degrees about the main wheel), landing (nose up 4 degrees). Fixed "
                             "wheels: drive (taxi) turns them; rotor (flying) turns the propeller. Part seat = the "
                             "cabin spot a pilot attaches to. No ground shadow.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "small_airplane"),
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
        sheet.save(os.path.join(a.out, f"small_airplane-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
