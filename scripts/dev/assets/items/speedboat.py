#!/usr/bin/env python3
""""speedboat" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root at the waterline: the hull; the sail clip bobs and rocks it) + windshield + seat (back
  rest) + motor (outboard, pivot on the transom: tilts up / down) + prop (pennant on its stern pole, pivot at
  the pole foot: sways) + leaf (the wave line under the hull: stays level and rolls by) + deck (drawing-less
  mount point in the cockpit: attach a rider there), the same in every style;
- ``PROPS``: proportions per style (hull length / depth, bow rise, windshield, motor, pole, wave);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states (motor_down, motor_up) + colour variants.

    python scripts/dev/assets/items/speedboat.py                     # every style: check sheets (no save)
    python scripts/dev/assets/items/speedboat.py --style simple --save

Water craft: no ground shadow (items rule), default motion sail (items row). Drawn side, facing right (bow
right, outboard motor at the stern on the left); the wave line's lowest point stands on y 0.
Rig coords: y down, x 0 under the hull's middle; light from the top left (shade lower right / underside).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, ribbon, thick  # noqa: E402

META = dict(id="speedboat", name="speedboat", emoji="1F6A4", group="travel_places", subgroup="transport-water",
            tags=["speedboat", "boat", "motorboat", "powerboat", "water", "transport", "outboard"], kind="vehicle",
            template="object_rigid", drawn="side", main="hull", tier=1,
            aliases=["speed boat", "motorboat", "motor boat", "powerboat", "runabout"])

SKELETON = {"body": (None, 2, "body"), "motor": ("body", 0, None), "leaf": ("body", 1, "leaf"),
            "prop": ("body", -1, "prop"), "seat": ("body", 1, None), "windshield": ("body", 3, None),
            "deck": ("body", 4, None)}

PROPS = {
    "rounded": {"x0": -118, "x1": 128, "yb": -13, "ds": -70, "db": -78, "kx": 20, "wx0": 4, "wx1": 50,
                "wh": 34, "wl": 18, "sx": -46, "sh": 22, "mw": 30, "mh": 30, "leg": 12, "px": -100, "ph": 50,
                "fl": 30, "fh": 18, "wy": -8, "wa": 4, "ww": 12, "wn": 3, "wext": 150},
    "simple": {"x0": -132, "x1": 140, "yb": -14, "ds": -60, "db": -70, "kx": 30, "wx0": 8, "wx1": 52,
               "wh": 30, "wl": 18, "sx": -46, "sh": 18, "mw": 24, "mh": 26, "leg": 9, "px": -114, "ph": 50,
               "fl": 30, "fh": 16, "wy": -7, "wa": 4, "ww": 9, "wn": 3, "wext": 162},
    "professional": {"x0": -134, "x1": 140, "yb": -18, "ds": -52, "db": -62, "kx": 40, "wx0": 12, "wx1": 54,
                     "wh": 26, "wl": 20, "sx": -40, "sh": 15, "mw": 22, "mh": 24, "leg": 7, "px": -124,
                     "ph": 58, "fl": 30, "fh": 15, "wy": -6, "wa": 3.5, "ww": 6.5, "wn": 3, "wext": 158},
}
CM_PER_PX = 2.1
MOTOR_UP = 58


def joints(P):
    wl = P["yb"] + 2
    return {"body": (0.0, wl), "motor": (P["x0"] + 2, P["ds"] + P["mh"] * 0.45),
            "leaf": (0.0, P["wy"]), "prop": (P["px"], P["ds"] + 4), "seat": (P["sx"], P["ds"] + 6),
            "windshield": ((P["wx0"] + P["wx1"]) / 2, deck_y(P, (P["wx0"] + P["wx1"]) / 2) + 4),
            "deck": (-20.0, deck_y(P, -20.0))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def deck_y(P, x):
    """The sheer line: low at the stern, rising gently to the bow tip."""
    t = (x - P["x0"]) / (P["x1"] - P["x0"])
    return P["ds"] + (P["db"] - P["ds"]) * t ** 1.6


def hull_pts(P, n_bow=10, n_deck=8, rake=6):
    """Hull side outline, clockwise from the stern's deck corner: deck aft -> bow tip, the bow sweeping down to
    the flat bottom, bottom aft to the transom (raked a little)."""
    x0, x1, yb, kx = P["x0"], P["x1"], P["yb"], P["kx"]
    pts = []
    for i in range(n_deck + 1):
        x = x0 + (x1 - x0) * i / n_deck
        pts.append((x, deck_y(P, x)))
    tip = pts[-1]
    for i in range(1, n_bow + 1):
        t = i / n_bow
        x = x1 + (kx - x1) * (1 - (1 - t) ** 2)
        y = tip[1] + (yb - tip[1]) * math.sin(t * math.pi / 2)
        pts.append((x, y))
    pts.append((x0 + rake, yb))
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def stripe_pts(P, top, bot, x_from, inset):
    """A band along the hull side between fractions top / bot of the side depth (0 = deck, 1 = bottom),
    from x_from to near the bow; returns a closed outline (stroke-none marking)."""
    x1 = P["x1"] - inset
    xs = [x_from + (x1 - x_from) * i / 10 for i in range(11)]

    def y_at(x, f):
        d = deck_y(P, x)
        bottom = P["yb"] if x <= P["kx"] else P["yb"] + (d - P["yb"]) * ((x - P["kx"]) / (P["x1"] - P["kx"])) ** 1.4
        return d + (bottom - d) * f
    upper = [(x, y_at(x, top)) for x in xs]
    lower = [(x, y_at(x, bot + (top - bot) * max(0.0, (x - (x1 - 60)) / 60))) for x in xs]
    return [(round(x, 2), round(y, 2)) for x, y in upper + lower[::-1]]


def windshield_pts(P):
    a, b = P["wx0"], P["wx1"]
    ya, yb_ = deck_y(P, a) + 3, deck_y(P, b) + 3
    top = deck_y(P, a) - P["wh"]
    return [(a, ya), (b, yb_), (a + P["wl"] * 0.2, top), (a - P["wl"] * 0.35, top)]


def spray_pts(P, reach, n_bow=16):
    """Bow wave: a foam mound under the bow filling the narrow wedge between the bow's underside and the wave
    line (narrow wedges fill with ink), from just aft of the keel point up the bow until the hull clears the
    water by ``reach`` px, then sloping down ahead of the bow."""
    bow = hull_pts(P, n_bow=n_bow)[-(n_bow + 1):-1][::-1]
    top = P["wy"] - P["wa"]
    out = [(P["kx"] - reach * 0.9, P["wy"]), (P["kx"] - reach * 0.4, P["yb"] + 3)]
    for x, y in bow:
        out.append((x, y + 3))
        if y < top - reach:
            break
    lx, ly = out[-1]
    out.append((lx + reach * 0.45, ly + (P["wy"] - ly) * 0.45))
    out.append((lx + reach * 0.8, P["wy"]))
    return [(round(x, 2), round(y, 2)) for x, y in out]


def wave_centre(P, n=48):
    """The wave line's centre: gentle crests, x from -wext to +wext."""
    e = P["wext"]
    return [(round(-e + 2 * e * i / n, 2),
             round(P["wy"] + P["wa"] * math.sin(2 * math.pi * P["wn"] * i / n + 0.6), 2)) for i in range(n + 1)]


def motor_pts(P):
    """Cowling box behind the transom (the motor's joint on the transom): rounded at the back."""
    j = joints(P)["motor"]
    x = P["x0"] - P["mw"] + 2
    y = P["ds"] - P["mh"] * 0.55 + 4
    return j, x, y


def draw_rounded(r, J, P):
    part(r, J, "body")
    hull = hull_pts(P)
    hull_f = even(fillet(hull, [14] + [8] * 7 + [10] + [10] * 10 + [12], 6), 3)
    r.poly(hull_f, "$hull", smooth=True)
    r.poly(even(fillet(stripe_pts(P, 0.16, 0.4, P["x0"] + 8, 18), 5), 3), "$trim", smooth=True, stroke="none")
    _, under = chord_split([(x + (3 if x < 0 else 0), y - 3) for x, y in hull_f], (P["x0"], P["yb"] - 14),
                           (P["x1"], P["yb"] - 30), least=8)
    if under:
        r.poly(even(under, 3), "$hull.shade", smooth=True, stroke="none")
    part(r, J, "windshield")
    r.poly(even(fillet(windshield_pts(P), 7), 3), "$glass", smooth=True)
    part(r, J, "seat")
    sx, d = P["sx"], deck_y(P, P["sx"])
    r.capsule((sx, d + 4), (sx - 4, d - P["sh"]), 9, 8, "$trim")
    part(r, J, "motor")
    (jx, jy), mx, my = motor_pts(P)
    bracket = [(P["x0"] - 4, jy - 7), (P["x0"] + 16, jy - 7), (P["x0"] + 16, jy + 7), (P["x0"] - 4, jy + 7)]
    r.capsule((mx + 13, my + P["mh"] - 6), (mx + 13, -4), P["leg"] / 2, P["leg"] / 2 - 1, "$metal")
    r.poly(even(fillet([(mx, my), (mx + P["mw"], my), (mx + P["mw"], my + P["mh"]), (mx, my + P["mh"])],
                       [12, 6, 6, 12], 6), 3), "$motor", smooth=True)
    r.poly(even(fillet(bracket, 5), 2.5), "$motor", smooth=True)
    part(r, J, "prop")
    px, d = P["px"], deck_y(P, P["px"])
    top = d - P["ph"]
    r.capsule((px, d + 6), (px, top + 2), 4.4, 4.4, "$metal")
    r.poly(even(fillet([(px, top), (px, top + P["fh"]), (px - P["fl"], top + P["fh"] * 0.5)], [3, 3, 5], 5), 2.5),
           "$flag", smooth=True)
    part(r, J, "leaf")
    r.poly(even(fillet(spray_pts(P, 34), 8), 3), "$foam", smooth=True)
    r.poly(thick(wave_centre(P), P["ww"]), "$water", smooth=True)
    part(r, J, "deck")


def draw_simple(r, J, P):
    part(r, J, "body")
    hull = hull_pts(P, n_bow=4, n_deck=2)
    r.poly(fillet(hull, [4, 0, 3, 3, 3, 3, 3, 3], 3), "$hull")
    r.poly(stripe_pts(P, 0.14, 0.36, P["x0"] + 6, 16), "$trim", stroke="none")
    _, dark = chord_split(hull, (P["x0"] - 10, P["yb"] - 2), (P["x1"] + 10, P["yb"] - 18), least=6)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    part(r, J, "windshield")
    r.poly(fillet(windshield_pts(P), 3, 3), "$glass")
    ws = windshield_pts(P)
    _, wdark = chord_split(ws, ((ws[0][0] + ws[3][0]) / 2 + 14, ws[3][1] - 4), (ws[1][0], ws[1][1] - 12), least=5)
    if wdark:
        r.poly(wdark, "$glass.shade", stroke="none")
    part(r, J, "seat")
    sx, d = P["sx"], deck_y(P, P["sx"])
    r.poly(fillet([(sx - 8, d + 4), (sx + 8, d + 4), (sx + 6, d - P["sh"]), (sx - 10, d - P["sh"])], 3, 3), "$trim")
    part(r, J, "motor")
    (jx, jy), mx, my = motor_pts(P)
    bracket = [(P["x0"] - 4, jy - 7), (P["x0"] + 16, jy - 7), (P["x0"] + 16, jy + 7), (P["x0"] - 4, jy + 7)]
    lx = mx + 11
    r.poly([(lx - P["leg"] / 2, my + P["mh"] - 4), (lx + P["leg"] / 2, my + P["mh"] - 4), (lx + P["leg"] / 2 - 1, -3),
            (lx - P["leg"] / 2 + 1, -3)], "$metal")
    box = fillet([(mx, my + 3), (mx + 4, my), (mx + P["mw"], my), (mx + P["mw"], my + P["mh"]), (mx + 2, my + P["mh"])],
                 3, 3)
    r.poly(box, "$motor")
    r.poly(bracket, "$motor")
    part(r, J, "prop")
    px, d = P["px"], deck_y(P, P["px"])
    top = d - P["ph"]
    r.poly([(px - 4.3, d + 6), (px + 4.3, d + 6), (px + 4.3, top), (px - 4.3, top)], "$metal")
    r.poly([(px, top), (px, top + P["fh"]), (px - P["fl"], top + P["fh"] * 0.5)], "$flag")
    part(r, J, "leaf")
    e, n = P["wext"], 12
    zig = [(-e + 2 * e * i / n, P["wy"] + (P["wa"] if i % 2 else -P["wa"])) for i in range(n + 1)]
    r.poly(fillet(spray_pts(P, 22, n_bow=6), 2, 3), "$foam")
    r.poly(thick(zig, P["ww"], join="mitre", cap="butt"), "$water")
    part(r, J, "deck")


def draw_professional(r, J, P):
    part(r, J, "body")
    hull = hull_pts(P, n_bow=12, n_deck=10, rake=5)
    r.poly(fillet(hull, [3] + [0] * 10 + [4] * 12 + [3], 3), "$hull")
    r.poly(stripe_pts(P, 0.12, 0.26, P["x0"] + 3, 8), "$trim", stroke="none")
    _, under = chord_split(hull, (P["x0"] - 10, P["yb"] - 9), (P["x1"], P["yb"] - 22), least=4)
    if under:
        r.poly(under, "$hull.shade", stroke="none")
    gloss = [(x, deck_y(P, x) + 16) for x in range(int(P["x0"]) + 30, 60, 10)]
    r.poly(ribbon(gloss, 3.2, 1.6, tip=6), "$hull.light", smooth=True, stroke="none")
    part(r, J, "windshield")
    ws = windshield_pts(P)
    r.poly(fillet(ws, [0, 0, 3, 3], 3), "$glass")
    r.poly([(ws[3][0] + 6, ws[3][1] + 4), (ws[3][0] + 11, ws[3][1] + 4), (ws[0][0] + 10, ws[0][1] - 6),
            (ws[0][0] + 5, ws[0][1] - 6)], "#ffffff", stroke="none")
    r.poly([(ws[2][0], ws[2][1]), (ws[1][0], ws[1][1]), (ws[1][0] - 5, ws[1][1]), (ws[2][0] - 3, ws[2][1] + 3)],
           "$glass.shade", stroke="none")
    part(r, J, "seat")
    sx, d = P["sx"], deck_y(P, P["sx"])
    r.poly(fillet([(sx - 7, d + 4), (sx + 7, d + 4), (sx + 5, d - P["sh"]), (sx - 9, d - P["sh"])],
                  [0, 0, 4, 4], 3), "$trim")
    r.poly([(sx + 2, d + 3), (sx + 7, d + 3), (sx + 5, d - P["sh"] + 2), (sx + 1, d - P["sh"] + 3)], "$trim.shade",
           stroke="none")
    part(r, J, "motor")
    (jx, jy), mx, my = motor_pts(P)
    bracket = [(P["x0"] - 4, jy - 7), (P["x0"] + 16, jy - 7), (P["x0"] + 16, jy + 7), (P["x0"] - 4, jy + 7)]
    lx = mx + 10
    r.poly([(lx - P["leg"] / 2, my + P["mh"] - 4), (lx + P["leg"] / 2, my + P["mh"] - 4),
            (lx + P["leg"] / 2 - 1, -2), (lx - P["leg"] / 2 + 1, -2)], "$metal")
    box = fillet([(mx, my + 6), (mx + 6, my), (mx + P["mw"], my), (mx + P["mw"], my + P["mh"]),
                  (mx + 3, my + P["mh"])], [5, 3, 0, 0, 4], 3)
    r.poly(box, "$motor")
    r.poly([(mx + 2, my + P["mh"] * 0.62), (mx + P["mw"], my + P["mh"] * 0.62), (mx + P["mw"], my + P["mh"]),
            (mx + 3, my + P["mh"])], "$motor.shade", stroke="none")
    r.ellipse(mx + 9, my + 6, 6, 2.6, "$motor.light", rotate=-8, stroke="none")
    r.poly(bracket, "$motor")
    part(r, J, "prop")
    px, d = P["px"], deck_y(P, P["px"])
    top = d - P["ph"]
    r.poly([(px - 2.3, d + 6), (px + 2.3, d + 6), (px + 2.3, top), (px - 2.3, top)], "$metal")
    r.poly([(px, top), (px, top + P["fh"]), (px - P["fl"] * 0.5, top + P["fh"] * 0.56),
            (px - P["fl"], top + P["fh"] * 0.5), (px - P["fl"] * 0.5, top + P["fh"] * 0.4)], "$flag")
    part(r, J, "leaf")
    wc = wave_centre(P)
    r.poly(even(spray_pts(P, 12), 2.5), "$foam", smooth=True)
    r.poly(thick(wc, P["ww"]), "$water", smooth=True)
    foam = [(x, y - P["ww"] * 0.25) for x, y in wc[14:34]]
    r.poly(ribbon(foam, 2.2, 1.0, tip=3), "$foam", smooth=True, stroke="none")
    part(r, J, "deck")


COLOURS = {
    "rounded": {"hull": "#e8443a", "trim": "#fff3dc", "glass": "#bfe3ff", "motor": "#9aa3ad", "metal": "#b8c4d2",
                "flag": "#ffd23f", "water": "#3d8bff", "foam": "#ffffff", "line": "#5a1410"},
    "simple": {"hull": "#e8443a", "trim": "#fff3dc", "glass": "#bfe3ff", "motor": "#9aa3ad", "metal": "#b8c4d2",
               "flag": "#ffd23f", "water": "#3d8bff", "foam": "#ffffff", "line": "#8e2a22"},
    "professional": {"hull": "#c94a3f", "trim": "#f8efdc", "glass": "#b9d6ee", "motor": "#9b9ea3",
                     "metal": "#c4cad1", "flag": "#e2b843", "water": "#3a7cc4", "foam": "#ffffff",
                     "line": "#521e19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"),
               "professional": ("#e2b843", "#5a4518")},
    "white": {"rounded": ("#f4f6f8", "#4a4f5a"), "simple": ("#f4f6f8", "#6b717c"),
              "professional": ("#eef0f2", "#4a4f57")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "short chunky toy hull with a big round windshield, pill motor leg and a fat wave band",
        "simple": "straight-sided cut-card hull with a chord shade, trapezoid windshield, block motor and a "
                  "zigzag wave band",
        "professional": "long low runabout with a stripe, raked framed windshield, detailed outboard, gloss "
                        "streak and a foam-crested wave line"}


def _size():
    """size_cm from the simple drawing's box (the middle style), at CM_PER_PX."""
    from src.gallery.visuals import rigs as R
    raw = _rig("simple").data
    x0, y0, x1, y1 = R.bounds(R.validate_rig(raw)[0])
    return {"h": round((y1 - y0) * CM_PER_PX), "w": round((x1 - x0) * CM_PER_PX)}


def _rig(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Speedboat", "vehicle", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.ground()
    return r


def build(style: str) -> Rig:
    r = _rig(style)
    r.asset(size_cm=_size())
    r.state("motor_down", {"motor": {"rotate": 0}})
    r.state("motor_up", {"motor": {"rotate": MOTOR_UP}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"hull": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} speedboat afloat, side view facing right: {LOOK[style]}; red "
                             f"hull, colour variants {', '.join(VARIANTS)}. Part deck = the cockpit spot a rider "
                             "attaches to; states motor_down / motor_up tilt the outboard; sail = bobbing on the "
                             "swell (pennant sways, wave line rolls by).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "speedboat"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"speedboat-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
