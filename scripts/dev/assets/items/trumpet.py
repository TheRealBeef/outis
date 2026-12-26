#!/usr/bin/env python3
"""Trumpet in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the brass tubing, both slide loops, the valve block and the flared bell, one
  hull) + mouthpiece (silver, another material, pivot where its shank enters the leadpipe) + piece_1 ... piece_3
  (the three valve finger buttons, each a pearl button on a stem that runs down behind the valve casing; pivot at
  the button: the items row's default motion ``ripple`` pops them up one after another, a fingering run) + grip
  (drawing-less hand point at the valve block), the same in every style;
- ``PROPS``: proportions per style (tube centre lines and thickness, loop bends, valve block, bell);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view.

    python scripts/dev/assets/items/trumpet.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/trumpet.py --style simple --save

Side view, level, as it is played: the mouthpiece on the left, the bell opening on the right (the working end),
the valve buttons on top. Rounded = a chunky toy horn (fat tubes, big round bell, one soft shade band under the
bell); simple = straight tubes with squared bends, a straight-sided cone bell with a faceted mouth, one straight
chord shade; professional = real-ratio slim tubing, a smooth flare, casings with ring creases, a hard shade
underneath and a white gloss streak on the bell. Holdable: the drawing-less ``grip`` part is where the right
hand closes on the valves (see the description for the attach offset).

Rig coords: y down, ground at y 0, x 0 under the drawing's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, thick  # noqa: E402

META = dict(id="trumpet", name="trumpet", emoji="1F3BA", group="objects", subgroup="musical-instrument",
            tags=["trumpet", "horn", "brass", "instrument", "music", "fanfare", "band", "jazz", "play", "holdable"],
            kind="object", template="object_rigid", size_cm={"h": 16, "w": 47}, drawn="side", main="brass", tier=1,
            aliases=["horn", "cornet", "bugle"])

SKELETON = {"body": (None, 0, "body"), "mouthpiece": ("body", -1, None), "piece_1": ("body", -1, None),
            "piece_2": ("body", -1, None), "piece_3": ("body", -1, None), "grip": ("body", 1, None)}
PIECES = ("piece_1", "piece_2", "piece_3")

PROPS = {
    "rounded": {"xm": -140, "xp": -116, "yu": -68, "yl": -20, "t": 14, "xl": -102, "xr": 44, "xv0": -60,
                "xv1": -12, "vt": -85, "vb": -9, "xb0": 6, "xb1": 138, "R": 38, "mr": 10, "rim": 11, "sh": 5,
                "bx": 7.5, "by": 5.5, "sw": 7, "fl": 2.4},
    "simple": {"xm": -142, "xp": -118, "yu": -62, "yl": -24, "t": 12, "xl": -102, "xr": 48, "xv0": -62,
               "xv1": -10, "vt": -78, "vb": -9, "xb0": 6, "xb1": 140, "R": 35, "mr": 8, "rim": 9, "sh": 4,
               "bx": 6.5, "by": 4.5, "sw": 7.4, "fl": 2.6},
    "professional": {"xm": -146, "xp": -124, "yu": -60, "yl": -27, "t": 8, "xl": -104, "xr": 46, "xv0": -54,
                     "xv1": -18, "vt": -76, "vb": -10, "xb0": 2, "xb1": 144, "R": 35, "mr": 7, "rim": 7, "sh": 3,
                     "bx": 6, "by": 3.4, "sw": 3.8, "fl": 2.8},
}


def joints(P):
    pitch = (P["xv1"] - P["xv0"]) / 3
    J = {"body": (0.0, (P["yu"] + P["yl"]) / 2), "mouthpiece": (P["xp"], P["yu"]),
         "grip": ((P["xv0"] + P["xv1"]) / 2, (P["vt"] + P["vb"]) / 2)}
    for k, pid in enumerate(PIECES):
        J[pid] = (round(P["xv0"] + pitch * (k + 0.5), 2), P["vt"] - P["by"] - 4)
    return J


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def bell_r(P, x):
    """The bell's half height at x: the tube's half thickness until xb0, then a flare growing to R at the mouth."""
    f = max(0.0, min(1.0, (x - P["xb0"]) / (P["xb1"] - P["xb0"])))
    return P["t"] / 2 + (P["R"] - P["t"] / 2) * f ** P["fl"]


def horn_pts(P, n=16):
    """Leadpipe + bell as one outline: along the top from the leadpipe start to the mouth, down the mouth line,
    back along the bottom."""
    xs = [P["xb0"] + (P["xb1"] - P["xb0"]) * j / n for j in range(n + 1)]
    top = [[P["xp"], P["yu"] - P["t"] / 2]] + [[round(x, 2), round(P["yu"] - bell_r(P, x), 2)] for x in xs]
    bot = [[round(x, 2), round(P["yu"] + bell_r(P, x), 2)] for x in reversed(xs)] + [[P["xp"], P["yu"] + P["t"] / 2]]
    return top + bot


def arc(cx, cy, rx, ry, a0, a1, n):
    return [[round(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * j / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + (a1 - a0) * j / n)), 2)] for j in range(n + 1)]


def loop_line(P, side, n=10, square=False):
    """Centre line of a slide loop: from inside the valve block along the lower tube, round the bend, up into
    the upper tube. side -1 = the left (tuning slide), +1 = the right loop."""
    rb = (P["yl"] - P["yu"]) / 2
    cy = (P["yu"] + P["yl"]) / 2
    if side < 0:
        x0, cx = P["xv0"] + 6, P["xl"] + rb
        if square:
            return [[x0, P["yl"]], [P["xl"], P["yl"]], [P["xl"], P["yu"]], [P["xl"] + 10, P["yu"]]]
        return [[x0, P["yl"]], [cx, P["yl"]]] + arc(cx, cy, rb, rb, 90, 270, n)[1:] + [[cx + 8, P["yu"]]]
    x0, cx = P["xv1"] - 6, P["xr"] - rb
    if square:
        return [[x0, P["yl"]], [P["xr"], P["yl"]], [P["xr"], P["yu"]], [P["xr"] - 10, P["yu"]]]
    return [[x0, P["yl"]], [cx, P["yl"]]] + arc(cx, cy, rb, rb, 90, -90, n)[1:] + [[cx - 8, P["yu"]]]


def piece_line(P, J, pid):
    """A valve stem from the button down behind the casing (deep enough that a ripple pop never shows its end)."""
    x, y = J[pid]
    return x, y, P["vt"] + 22


def draw_rounded(r, J, P):
    t, yu = P["t"], P["yu"]
    part(r, J, "body")
    r.poly(even(soft(horn_pts(P)[1:-1], 6), 4), "$brass", smooth=True)
    r.capsule([P["xp"] + t / 2, yu], [P["xb0"] + 20, yu], t / 2, fill="$brass")
    for side in (-1, 1):
        r.poly(even(thick(loop_line(P, side), t, cap="butt"), 4), "$brass", smooth=True)
    r.rrect(P["xv0"], P["vt"], P["xv1"] - P["xv0"], P["vb"] - P["vt"], 9, "$brass")
    r.rrect(P["xv0"] + 4, P["vb"] - 4, P["xv1"] - P["xv0"] - 8, 4 - P["vb"], 5, "$brass")
    xm = P["xb1"] - P["mr"]
    r.ellipse(xm, yu, P["mr"], P["R"], "$brass")
    x0 = P["xb0"] + (P["xb1"] - P["xb0"]) * 0.42
    xs = [x0 + (xm - x0) * j / 12 for j in range(13)]
    low = [[x, yu + bell_r(P, x) - 4] for x in xs]
    up = [[x, yu + bell_r(P, x) * 0.45 - 4] for x in xs]
    r.poly(even(soft(low + up[::-1], 5), 3), "$brass.shade", smooth=True, stroke="none")
    r.ellipse(xm + 1, yu, P["mr"] * 0.55, P["R"] - 7, "$throat", stroke="none")
    part(r, J, "mouthpiece")
    xm0, xp = P["xm"], P["xp"]
    r.poly(even(soft([[xm0 + 4, yu - P["rim"]], [xm0 + 12, yu - P["rim"] + 2], [xp + 8, yu - P["sh"]],
                      [xp + 8, yu + P["sh"]], [xm0 + 12, yu + P["rim"] - 2], [xm0 + 4, yu + P["rim"]]], 4), 3),
           "$silver", smooth=True)
    r.ellipse(xm0 + 5, yu, 5, P["rim"], "$silver")
    for pid in PIECES:
        part(r, J, pid)
        x, y, y1 = piece_line(P, J, pid)
        r.capsule([x, y], [x, y1], P["sw"] / 2, fill="$silver")
        r.ellipse(x, y, P["bx"], P["by"], "$pearl")
    part(r, J, "grip")


def draw_simple(r, J, P):
    t, yu, R = P["t"], P["yu"], P["R"]
    part(r, J, "body")
    xm = P["xb1"] - P["mr"]
    mid = P["xb0"] + (xm - P["xb0"]) * 0.62
    rm = R * 0.42
    horn = [[P["xp"], yu - t / 2], [P["xb0"], yu - t / 2], [mid, yu - rm], [xm, yu - R], [xm, yu + R],
            [mid, yu + rm], [P["xb0"], yu + t / 2], [P["xp"], yu + t / 2]]
    r.poly(fillet(horn, [2, 0, 3, 2, 2, 3, 0, 2]), "$brass")
    for side in (-1, 1):
        r.poly(fillet(thick(loop_line(P, side, square=True), t, join="mitre", cap="butt"), 2), "$brass")
    blk = [[P["xv0"], P["vt"]], [P["xv1"], P["vt"]], [P["xv1"], P["vb"]], [P["xv0"], P["vb"]]]
    r.poly(fillet(blk, 3), "$brass")
    r.poly(fillet([[P["xv0"] + 4, P["vb"] - 2], [P["xv1"] - 4, P["vb"] - 2], [P["xv1"] - 6, 0],
                   [P["xv0"] + 6, 0]], 2), "$brass")
    mouth = [[round(xm + P["mr"] * math.cos(math.radians(a)), 2), round(yu + R * math.sin(math.radians(a)), 2)]
             for a in range(-90, 271, 45)][:-1]
    r.poly(mouth, "$brass")
    lit, dark = shade_split(horn, (P["xb0"] + 20, yu + t / 2 + 6), (xm, yu + R * 0.25), least=6)
    if dark:
        r.poly(dark, "$brass.shade", stroke="none")
    lit, dark = shade_split(blk, (P["xv1"] - 18, P["vb"]), (P["xv1"], P["vt"] + 22), least=6)
    if dark:
        r.poly(dark, "$brass.shade", stroke="none")
    inner = [[round(xm + 1 + P["mr"] * 0.5 * math.cos(math.radians(a)), 2),
              round(yu + (R - 6) * math.sin(math.radians(a)), 2)] for a in range(-90, 271, 45)][:-1]
    r.poly(inner, "$throat", stroke="none")
    part(r, J, "mouthpiece")
    xm0, xp = P["xm"], P["xp"]
    r.poly(fillet([[xm0, yu - P["rim"]], [xm0 + 7, yu - P["rim"]], [xp + 8, yu - P["sh"]], [xp + 8, yu + P["sh"]],
                   [xm0 + 7, yu + P["rim"]], [xm0, yu + P["rim"]]], [2, 1, 0, 0, 1, 2]), "$silver")
    for pid in PIECES:
        part(r, J, pid)
        x, y, y1 = piece_line(P, J, pid)
        r.rect(x - P["sw"] / 2, y, P["sw"], y1 - y, "$silver")
        r.poly(fillet([[x - P["bx"], y - P["by"]], [x + P["bx"], y - P["by"]], [x + P["bx"], y + P["by"]],
                       [x - P["bx"], y + P["by"]]], 2), "$pearl")
    part(r, J, "grip")


def draw_professional(r, J, P):
    t, yu, R = P["t"], P["yu"], P["R"]
    part(r, J, "body")
    horn = even(horn_pts(P, 24), 3)
    r.poly(horn, "$brass", smooth=True)
    for side in (-1, 1):
        r.poly(even(thick(loop_line(P, side, 12), t, cap="butt"), 3), "$brass", smooth=True)
    xv0, xv1, vt, vb = P["xv0"], P["xv1"], P["vt"], P["vb"]
    r.rrect(xv0, vt, xv1 - xv0, vb - vt, 2.5, "$brass")
    pitch = (xv1 - xv0) / 3
    for k in range(3):
        x = xv0 + pitch * k
        r.rrect(x + 1.5, vb - 1, pitch - 3, 1 - vb, 1.5, "$brass")
    xm = P["xb1"] - P["mr"]
    r.ellipse(xm, yu, P["mr"], R, "$brass")
    xs = [P["xb0"] + 12 + (xm - P["xb0"] - 12) * j / 14 for j in range(15)]
    low = [[x, yu + bell_r(P, x) - 0.8] for x in xs]
    up = [[x, yu + bell_r(P, x) * 0.52] for x in xs]
    r.poly(low + up[::-1], "$brass.shade", stroke="none")
    for k in (1, 2):
        x = xv0 + pitch * k
        r.rect(x - 1.9, vt + 3, 3.8, vb - vt - 5, "$brass.shade", stroke="none")
    r.rect(xv1 - 5, vt + 3, 4, vb - vt - 5, "$brass.shade", stroke="none")
    for y in (vt + 7, vb - 6):
        r.rect(xv0 + 1, y - 1.9, xv1 - xv0 - 2, 3.8, "$brass.shade", stroke="none")
    r.poly(even(thick([[xv0 - 30, P["yl"] + 1.6], [xv0 + 2, P["yl"] + 1.6]], 3.5, cap="butt"), 3),
           "$brass.shade", stroke="none")
    r.ellipse(xm + 1, yu, P["mr"] * 0.6, R - 4, "$throat", stroke="none")
    gl = [[x, yu - bell_r(P, x) + 3.5] for x in xs[5:13]]
    gl2 = [[x, yu - bell_r(P, x) * 0.78] for x in xs[5:13]]
    r.poly(gl + gl2[::-1], "$brass.light", smooth=True, stroke="none")
    r.rect(P["xp"] + 6, yu - t / 2 + 1.2, 70, 3.6, "$brass.light", stroke="none")
    part(r, J, "mouthpiece")
    xm0, xp = P["xm"], P["xp"]
    r.poly(even([[xm0 + 2, yu - P["rim"]], [xm0 + 6, yu - P["rim"] + 1], [xm0 + 10, yu - 3.4], [xp + 6, yu - P["sh"]],
                 [xp + 6, yu + P["sh"]], [xm0 + 10, yu + 3.4], [xm0 + 6, yu + P["rim"] - 1], [xm0 + 2, yu + P["rim"]]],
                3), "$silver", smooth=True)
    r.ellipse(xm0 + 2.5, yu, 2.5, P["rim"], "$silver")
    for pid in PIECES:
        part(r, J, pid)
        x, y, y1 = piece_line(P, J, pid)
        r.rect(x - P["sw"] / 2, y, P["sw"], y1 - y, "$silver")
        r.ellipse(x, y, P["bx"], P["by"], "$pearl")
    part(r, J, "grip")


COLOURS = {
    "rounded": {"brass": "#ffc12e", "silver": "#b8c4d2", "pearl": "#fff3dc", "throat": "#b5770f",
                "line": "#5a3a10"},
    "simple": {"brass": "#f7b733", "silver": "#b8c4d2", "pearl": "#fff3dc", "throat": "#b8800f",
               "line": "#946e1f"},
    "professional": {"brass": "#e2b843", "silver": "#c4cad1", "pearl": "#f8efdc", "throat": "#9a7418",
                     "line": "#5a4a1b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the trumpet: the shared skeleton and metadata, that style's drawing and view."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Trumpet", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.view("side", {})
    x0, y0, x1, y1 = bounds(r.shapes())
    g = next(p for p in r.data["parts"] if p["id"] == "grip")["joint"]
    fx, fy = round(-g[0] / (x1 - x0), 2), round(-g[1] / (y1 - y0), 2)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} brass trumpet seen from the side, level, mouthpiece (silver) on the left and the "
        "flared bell opening on the right, three pearl valve buttons on top, a slide loop either side of the "
        "valves. Default motion ripple: the three valve buttons (parts piece_1 ... piece_3) pop up one after "
        "another like a fingering run. " + r.wear_text() + " The mouthpiece (part 'mouthpiece', pivot at its shank) reaches back towards the player's lips; facing left, mirror with scale_x -1.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "trumpet"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"trumpet-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
