#!/usr/bin/env python3
"""A daisy-like meadow flower in rounded / simple / professional from one shared structure
(Manual/Agent/Guides/Making assets prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style).
Light on purpose: cutout scenery draws up to 20 per scene (4 parts, about 10-13 shapes per style).

    python scripts/dev/assets/items/flower.py                        # every style: check sheets
    python scripts/dev/assets/items/flower.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the stem. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="flower", name="flower", group="animals_nature", subgroup="plant-flower",
            tags=["flower", "daisy", "meadow", "plant", "nature"], kind="plant", template="plant",
            size_cm=35, drawn="side", main="petal", aliases=["daisy", "meadow flower", "wildflower"])

SKELETON = {
    "stem_1": (None, 0, None), "leaf": ("stem_1", 1, 0.15), "stem_2": ("stem_1", 0, 0.1),
    "bloom": ("stem_2", 2, 0.2),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "leaf": "leaf", "bloom": "bloom"}

PROPS = {
    "rounded": {"by": 116, "R": 36, "rc": 14, "sw": 10, "st": 8, "bx": 4, "sj": 58, "n": 8},
    "simple": {"by": 120, "R": 33, "rc": 13, "sw": 8, "st": 6, "bx": 3, "sj": 60, "n": 8},
    "professional": {"by": 128, "R": 30, "rc": 10, "sw": 5, "st": 3.6, "bx": 5, "sj": 64, "n": 13},
}


def joints(P):
    return {"stem_1": (0, 0), "stem_2": (P["bx"] * 0.3, -P["sj"]), "leaf": (0.5, -P["sj"] * 0.42),
            "bloom": (P["bx"], -P["by"])}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def polar(cx, cy, rr, deg):
    a = math.radians(deg)
    return (round(cx + rr * math.cos(a), 2), round(cy + rr * math.sin(a), 2))


def draw_rounded(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    part(r, J, "stem_1").capsule([0, -sw], [x2, y2 - 4], sw, st + 0.6, "$stem")
    part(r, J, "leaf").poly(_leaf(J["leaf"], 34, 15, -40), "$stem", smooth=True)
    part(r, J, "stem_2").capsule([x2, y2 + 4], [bx, by + P["rc"]], st + 0.6, st, "$stem")
    part(r, J, "bloom")
    R, n = P["R"], P["n"]
    for i in range(n):
        a = 360 * i / n - 90
        px, py = polar(bx, by, R * 0.56, a)
        r.ellipse(px, py, R * 0.46, R * 0.34, "$petal", rotate=a)
    r.circle(bx, by, P["rc"], "$centre")
    r.poly(crescent(bx, by, P["rc"] - 1.5, P["rc"] - 1.5, -20, 150, P["rc"] * 0.42), "$centre.shade",
           smooth=True, stroke="none")


def _leaf(at, length, width, deg, tip=0.5):
    """Smooth lance leaf from its root at `at`, `length` long at `deg` (0 = right, -90 = up), evenly spaced
    points (soft tip)."""
    x0, y0 = at
    a = math.radians(deg)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    pts = []
    k = 9
    for side in (1, -1):
        rng = range(k + 1) if side == 1 else range(k, -1, -1)
        for j in rng:
            t = j / k
            w = width / 2 * math.sin(math.pi * min(1.0, t ** 0.85)) * (1 - tip * t ** 3)
            pts.append((round(x0 + ux * length * t + nx * w * side, 2), round(y0 + uy * length * t + ny * w * side, 2)))
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 0.5:
            out.append(p)
    if math.dist(out[0], out[-1]) < 0.5:
        out.pop()
    return out


def petal_star(cx, cy, R, r_in, n, half=16.0, rot=-90.0):
    """One straight-sided ring of n blades with faceted tips: notch at r_in between blades."""
    pts = []
    for i in range(n):
        a = rot + 360 * i / n
        pts += [polar(cx, cy, r_in, a - 180 / n), polar(cx, cy, R * 0.78, a - half),
                polar(cx, cy, R, a - half * 0.45), polar(cx, cy, R, a + half * 0.45),
                polar(cx, cy, R * 0.78, a + half)]
    return pts


def draw_simple(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    part(r, J, "stem_1").poly([[-sw, 0], [x2 - st - 0.6, y2 - 6], [x2 + st + 0.6, y2 - 6], [sw, 0]], "$stem")
    lx, ly = J["leaf"]
    part(r, J, "leaf").poly([[lx - 2, ly + 3], [lx + 12, ly - 12], [lx + 30, ly - 22], [lx + 17, ly - 4],
                             [lx + 2, ly + 5]], "$stem")
    part(r, J, "stem_2").poly([[x2 - st - 0.6, y2 + 4], [bx - st, by + P["rc"]], [bx + st, by + P["rc"]],
                               [x2 + st + 0.6, y2 + 4]], "$stem")
    part(r, J, "bloom")
    R, rc = P["R"], P["rc"]
    ring = petal_star(bx, by, R, rc - 3, P["n"])
    _, dark = chord_split(ring, (bx - R * 0.25, by + R), (bx + R, by - R * 0.05), least=6)
    r.poly(ring, "$petal")
    if dark:
        r.poly(dark, "$petal.shade", stroke="none")
    disc = [polar(bx, by, rc, 360 * i / 8 + 22.5) for i in range(8)]
    r.poly(disc, "$centre")
    _, dd = chord_split(disc, (bx - rc * 0.3, by + rc), (bx + rc, by - rc * 0.1), least=3)
    if dd:
        r.poly(dd, "$centre.shade", stroke="none")


def petal_ring(cx, cy, R, r_in, n, rot, sx=1.0):
    """SVG path: n slim petals as one ring, each a cubic loop from notch to notch through its rounded tip;
    sx squashes the ring sideways (the head turned a little)."""
    def p(rr, deg):
        x, y = polar(0, 0, rr, deg)
        return f"{cx + x * sx:.2f},{cy + y:.2f}"
    step = 360 / n
    d = f"M{p(r_in, rot - step / 2)}"
    for i in range(n):
        a = rot + step * i
        d += f" C{p(R * 1.12, a - step * 0.55)} {p(R * 1.12, a + step * 0.55)} {p(r_in, a + step / 2)}"
    return d + " Z"


def draw_professional(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    # one slim curved stem from the ground to the head (stem_2 = its upper pivot, no drawing): two stroked
    # stem pieces would get a colour-edge seam across the stem where they overlap
    xm = (x2 + bx) / 2
    part(r, J, "stem_1").poly([[-sw, 0], [-sw * 0.8, y2 / 2], [x2 - st - 0.3, y2], [xm - st, (y2 + by) / 2],
                               [bx - st * 0.8, by + 8], [bx + st * 0.8, by + 8], [xm + st, (y2 + by) / 2],
                               [x2 + st + 0.3, y2], [sw * 0.8, y2 / 2], [sw, 0]], "$stem", smooth=True)
    lx, ly = J["leaf"]
    blade = _leaf((lx, ly), 36, 11, -48, tip=0.8)
    part(r, J, "leaf").poly(blade, "$stem", smooth=True)
    half = len(blade) // 2
    r.poly(blade[:half + 1], "$stem.shade", smooth=True, stroke="none")
    part(r, J, "stem_2")
    part(r, J, "bloom")
    R, rc, n = P["R"], P["rc"], P["n"]
    r.path(petal_ring(bx, by, R, rc * 0.6, n, -90 + 180 / n, 0.92), "$petal.shade")
    r.path(petal_ring(bx, by, R * 0.9, rc * 0.6, n, -90, 0.92), "$petal")
    r.circle(bx, by, rc, "$centre")
    r.poly(crescent(bx, by, rc - 1, rc - 1, -10, 160, rc * 0.45), "$centre.shade", smooth=True, stroke="none")
    r.ellipse(bx - rc * 0.35, by - rc * 0.45, rc * 0.42, rc * 0.16, "$centre.light", rotate=-30, stroke="none")


COLOURS = {
    "rounded": {"petal": "#ffd23f", "centre": "#e0782a", "stem": "#5cc46a", "line": "#5a4410"},
    "simple": {"petal": "#ffd23f", "centre": "#c98a4b", "stem": "#5cc46a", "line": "#866814"},
    "professional": {"petal": "#e2b843", "centre": "#a9662f", "stem": "#4e9a58", "line": "#5a4a1b"},
}
VARIANTS = {
    "rounded": {"white": {"petal": "#fdfbf4"}, "pink": {"petal": "#ff8fa3", "line": "#5a1a28"}},
    "simple": {"white": {"petal": "#fdfbf4"}, "pink": {"petal": "#ff8fa3", "line": "#8a3346"}},
    "professional": {"white": {"petal": "#f6f3ea"}, "pink": {"petal": "#e08a9c", "line": "#5a2733"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat oval petals round a button centre on a pill stem",
        "simple": "one faceted ring of flat-ended petals, octagon centre, straight chord shade",
        "professional": "two rings of slim petals, domed centre with shade and gloss, slim stem"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Flower", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["merge_outline"] = ["stem_1", "stem_2", "leaf"]
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} daisy-like meadow flower, side view: {LOOK[style]}; stem_1 "
                             "planted at the ground, leaf on it, stem_2 and the bloom trail as it sways; colour "
                             "variants white / pink (yellow default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23h", "flower"),
                    help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"flower-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
