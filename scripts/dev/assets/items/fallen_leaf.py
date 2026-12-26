#!/usr/bin/env python3
"""Fallen leaf in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole leaf: blade + stalk, joint at the blade's centre so drift / spin turn it
  about its middle), the same in every style;
- ``PROPS``: proportions per style (blade length / width, widest place, midrib bend, stalk, veins);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the red / yellow colour variants.

    python scripts/dev/assets/items/fallen_leaf.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/fallen_leaf.py --style simple --save

One autumn leaf lying at a slant, tip up and right, stalk down and left (like a long thin thing), a gentle curl
in the midrib. Styles differ by shape language: rounded = one soft plump egg blade with a soft tip, a pill stalk,
a fat pale midrib and two pairs of pill veins, flat (no shade, no gloss); simple = cut-card blade: straight-sided
facets with a pointed tip, the lower-right half cut off by the straight midrib in one hard shade, two straight
vein slivers; professional = real-ratio beech-like blade with a toothed edge, a tapered stalk, thin pale midrib
and vein pairs, the lower-right half in a hard shade and a white gloss streak on the upper half.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, ribbon  # noqa: E402

META = dict(id="fallen_leaf", name="fallen leaf", emoji="1F342", group="animals_nature", subgroup="plant-other",
            tags=["leaf", "fallen leaf", "autumn", "fall", "leaves", "nature", "season"], kind="plant",
            template="object_rigid", size_cm={"h": 9.0, "w": 9.0}, drawn="side", main="leaf", tier=1,
            aliases=["autumn leaf", "fall leaf", "dry leaf"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"L": 132, "W": 50, "p": 0.8, "q": 1.0, "bend": -7, "stalk": 26, "sw": 10,
                "veins": [(0.36, 0.55), (0.6, 0.5)], "rib": 7.0, "vein": 5.0},
    "simple": {"L": 138, "W": 46, "stalk": 26, "sw": 9, "veins": [(0.34, 0.62), (0.6, 0.55)], "vein": 5.0},
    "professional": {"L": 142, "W": 44, "p": 0.78, "q": 1.25, "bend": -5, "stalk": 28, "sw": 5.0, "teeth": 13,
                     "tooth": 0.035, "veins": [(0.22, 0.6), (0.38, 0.66), (0.54, 0.62), (0.7, 0.52)],
                     "rib": 3.4, "vein": 2.2},
}
LEAN = -45.0


def axes():
    a = math.radians(LEAN)
    d = (math.cos(a), math.sin(a))
    n = (-math.sin(a), math.cos(a))
    return d, n


def joints(P):
    return {"body": (0.0, 0.0)}


def to_xy(P, u, v):
    """Blade coords (u along the midrib from the base, v across, + = lower right) -> rig px; the blade's middle
    sits on (0, 0) and the midrib curls by ``bend``."""
    d, n = axes()
    t = u / P["L"]
    v = v + P.get("bend", 0.0) * math.sin(math.pi * min(max(t, 0.0), 1.0))
    u = u - P["L"] * 0.5
    return (round(d[0] * u + n[0] * v, 2), round(d[1] * u + n[1] * v, 2))


def half_width(P, t):
    return P["W"] * math.sin(math.pi * t ** P["p"]) ** P["q"]


def blade_uv(P, n=40, teeth=0, tooth=0.0):
    """The blade outline in (u, v): up the - side from the base to the tip, back down the + side."""
    up, down = [], []
    for i in range(n + 1):
        t = i / n
        h = half_width(P, t)
        if teeth:
            h *= 1 - tooth * abs(math.sin(math.pi * teeth * t)) * (0.3 + 0.7 * math.sin(math.pi * t))
        up.append((t * P["L"], -h))
        down.append((t * P["L"], h))
    return up + list(reversed(down[1:-1]))


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def xy(P, pts):
    return [to_xy(P, u, v) for u, v in pts]


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(xy(P, blade_uv(P, 48)), 3), "$leaf", smooth=True)
    r.capsule(to_xy(P, 6, 0), to_xy(P, -P["stalk"], 0), P["sw"] / 2, P["sw"] / 2.6, fill="$stalk")
    rib = [to_xy(P, u, 0) for u in range(4, int(P["L"] * 0.84), 4)]
    r.poly(ribbon(rib, P["rib"], P["rib"] * 0.6), "$vein", stroke="none", smooth=True)
    for s, k in P["veins"]:
        u = s * P["L"]
        h = half_width(P, s) * k
        for sg in (-1, 1):
            r.capsule(to_xy(P, u, 0), to_xy(P, u + h * 0.75, sg * h), P["vein"] / 2, fill="$vein", stroke="none")


SIMPLE_SIDE = [(0.0, 0.3), (0.12, 0.78), (0.36, 1.0), (0.6, 0.8), (0.8, 0.4), (0.9, 0.17), (1.0, 0.0)]


def simple_blade(P):
    L, W = P["L"], P["W"]
    side = SIMPLE_SIDE[:-1]
    up = [(L * t, -W * w) for t, w in side]
    down = [(L * t, W * w) for t, w in side]
    return up + [(L, 0.0)] + list(reversed(down))


def draw_simple(r, J, P):
    part(r, J, "body")
    uv = simple_blade(P)
    rad = [2.5] * len(uv)
    rad[len(uv) // 2] = 0
    pts = fillet(xy(P, uv), rad, n=3)
    r.poly(pts, "$leaf")
    sw = P["sw"] / 2
    r.poly(xy(P, [(6, -sw * 0.8), (-P["stalk"], -sw * 0.55), (-P["stalk"], sw * 0.55), (6, sw * 0.8)]), "$stalk")
    lit, dark = chord_split(pts, to_xy(P, -10, 0), to_xy(P, P["L"] + 10, 0), least=6)
    if dark:
        r.poly(dark, "$leaf.shade", stroke="none")
    for s, k in P["veins"]:
        u, h, w = s * P["L"], half_width_simple(P, s) * k, P["vein"] / 2
        r.poly(xy(P, [(u - w, 0), (u + h * 0.7, -h + w * 0.3), (u + h * 0.7 + w * 1.6, -h + w * 0.3), (u + w, 0)]),
               "$vein", stroke="none")
        r.poly(xy(P, [(u - w, 0), (u + h * 0.7, h - w * 0.3), (u + h * 0.7 + w * 1.6, h - w * 0.3), (u + w, 0)]),
               "$vein", stroke="none")


def half_width_simple(P, s):
    side = SIMPLE_SIDE
    for (t0, w0), (t1, w1) in zip(side, side[1:]):
        if t0 <= s <= t1:
            return P["W"] * (w0 + (w1 - w0) * (s - t0) / (t1 - t0))
    return 0.0


def draw_professional(r, J, P):
    part(r, J, "body")
    r.poly(ribbon([to_xy(P, u, 0) for u in (8, 0, -P["stalk"] * 0.5, -P["stalk"])], P["sw"], P["sw"] * 0.7),
           "$stalk")
    r.poly(xy(P, blade_uv(P, 72, P["teeth"], P["tooth"])), "$leaf")
    n = 40
    edge = [(i / n * P["L"], half_width(P, i / n) * 0.9) for i in range(1, n)]
    r.poly(xy(P, [(P["L"] * 0.02, 1.0)] + edge + [(P["L"] * 0.97, 0.6)] +
              [(i / n * P["L"], 1.0) for i in range(n - 1, 1, -1)]), "$leaf.shade", stroke="none")
    rib = [to_xy(P, u, 0) for u in range(2, int(P["L"] * 0.94), 4)]
    r.poly(ribbon(rib, P["rib"], P["rib"] * 0.35), "$vein", stroke="none")
    for s, k in P["veins"]:
        u = s * P["L"]
        h = half_width(P, s) * k
        for sg in (-1, 1):
            r.poly(ribbon([to_xy(P, u, 0), to_xy(P, u + h * 0.45, sg * h * 0.55), to_xy(P, u + h * 0.85, sg * h)],
                          P["vein"], P["vein"] * 0.4), "$vein", stroke="none")
    g = to_xy(P, P["L"] * 0.32, -P["W"] * 0.6)
    r.ellipse(g[0], g[1], P["L"] * 0.08, P["W"] * 0.05, "#ffffff", rotate=LEAN, stroke="none")


COLOURS = {
    "rounded": {"leaf": "#ff7a2e", "vein": "#ffc46b", "stalk": "#b8662c", "line": "#5a2410"},
    "simple": {"leaf": "#ff9a2e", "vein": "#ffd08a", "stalk": "#c97a3a", "line": "#8a4510"},
    "professional": {"leaf": "#d9843a", "vein": "#efc98e", "stalk": "#975f3c", "line": "#573015"},
}
VARIANTS = {
    "red": {
        "rounded": {"leaf": "#e8443a", "vein": "#ffb08a", "stalk": "#a8442c", "line": "#5a1410"},
        "simple": {"leaf": "#e8443a", "vein": "#ffb59a", "stalk": "#b85a3a", "line": "#8a2218"},
        "professional": {"leaf": "#c94a3f", "vein": "#eab0a0", "stalk": "#8a4a34", "line": "#501d19"},
    },
    "yellow": {
        "rounded": {"leaf": "#ffd23f", "vein": "#fff3dc", "stalk": "#c9902c", "line": "#5a4210"},
        "simple": {"leaf": "#ffd23f", "vein": "#fff3dc", "stalk": "#c99a3a", "line": "#8a6a10"},
        "professional": {"leaf": "#e2b843", "vein": "#f8efdc", "stalk": "#a07a3c", "line": "#5a4818"},
    },
    "brown": {
        "rounded": {"leaf": "#c98a4b", "vein": "#f0c890", "stalk": "#8a5a2c", "line": "#4a2a10"},
        "simple": {"leaf": "#c98a4b", "vein": "#f0d0a0", "stalk": "#9a6a3a", "line": "#6a4018"},
        "professional": {"leaf": "#975f3c", "vein": "#d9b48e", "stalk": "#6a4228", "line": "#3c2618"},
    },
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a plump soft egg blade with a pill stalk and fat pale veins, flat",
        "simple": "a straight-sided faceted blade, the lower-right half in one hard chord shade",
        "professional": "a toothed real-ratio blade, thin pale veins, hard half shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fallen leaf", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.data["description"] = (f"{style.capitalize()} fallen autumn leaf lying at a slant: {LOOK[style]}; colour "
                             "variants red, yellow, brown; drifts by default.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "fallen_leaf"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fallen_leaf-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
