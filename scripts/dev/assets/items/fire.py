#!/usr/bin/env python3
"""Fire in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: the flame) + glow (state-only halo behind it, ``Rig.glow``), the same in every
  style; states lit (glow on, flicker wavers it) / low (a small dying flame, no glow);
- ``PROPS``: proportions per style (flame height, base radius, tongue tips);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/fire.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/fire.py --style simple --save

Styles differ by shape language: rounded = overlapping soft blobs (a round base + three soft teardrop tongues)
united by a thick deep ink, yellow teardrop core, soft lower-right crescent; simple = cut-card flame (straight
sides, sharp tips, faceted base), faceted yellow core, one straight-chord shade; professional = slender realistic
flame of three colour layers (red-orange, orange, yellow) with licking tongues, hard right shade strip and a pale
light streak in the core.

Rig coords: y down, the flame's base on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="fire", name="fire", emoji="1F525", group="travel_places", subgroup="sky & weather",
            tags=["fire", "flame", "burning", "hot", "campfire", "lit"], kind="prop", template="object_rigid",
            size_cm={"h": 60, "w": 36}, drawn="side", main="flame", tier=1, aliases=["flame", "flames"])

SKELETON = {"body": (None, 0), "prop": ("body", 1)}

PROPS = {
    "rounded": {"H": 150, "R": 44, "glow_y": -56, "glow_r": 46},
    "simple": {"H": 154, "R": 48, "glow_y": -58, "glow_r": 46},
    "professional": {"H": 158, "R": 50, "glow_y": -60, "glow_r": 44},
}


def joints(P):
    return {"body": (0, 0), "glow": (0, P["glow_y"]), "prop": (0, -4)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def teardrop(cx, cy, rb, tx, ty, bend=0.0, step=7.0):
    """Evenly spaced points of a soft teardrop: a circle (cx, cy, rb) drawn out to a tip (tx, ty); ``bend`` px
    curls both flanks sideways (a flame tongue leaning)."""
    dx, dy = tx - cx, ty - cy
    d = math.hypot(dx, dy)
    base = math.atan2(dy, dx)
    off = math.acos(max(-1.0, min(1.0, rb / d)))
    t1, t2 = base + off, base - off + 2 * math.pi
    nx, ny = -dy / d, dx / d

    def flank(px, py, reverse):
        n = max(3, int(math.hypot(tx - px, ty - py) / step))
        out = []
        for i in range(1, n):
            s = i / n
            mx, my = px + (tx - px) * s, py + (ty - py) * s
            k = bend * math.sin(math.pi * s) * (1 - s * 0.3)
            out.append((mx + nx * k, my + ny * k))
        return out[::-1] if reverse else out
    p1 = (cx + rb * math.cos(t1), cy + rb * math.sin(t1))
    p2 = (cx + rb * math.cos(t2), cy + rb * math.sin(t2))
    arc = []
    n = max(6, int(rb * (t2 - t1) / step))
    for i in range(n + 1):
        a = t1 + (t2 - t1) * i / n
        arc.append((cx + rb * math.cos(a), cy + rb * math.sin(a)))
    pts = [(tx, ty)] + flank(*p1, reverse=True) + arc + flank(*p2, reverse=False)
    return [(round(x, 2), round(y, 2)) for x, y in pts]


def draw_rounded(r, J, P):
    R, H = P["R"], P["H"]
    part(r, J, "body")
    r.circle(0, -R, R, "$flame")
    r.poly(teardrop(2, -R - 12, R * 0.8, -6, -H, bend=-8), "$flame", smooth=True)
    r.poly(teardrop(-20, -R - 14, R * 0.52, -44, -H * 0.72, bend=6), "$flame", smooth=True)
    r.poly(teardrop(20, -R - 16, R * 0.56, 38, -H * 0.8, bend=-6), "$flame", smooth=True)
    r.poly(crescent(0, -R, R - 4, R - 4, -20, 95, 11), "$flame.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    r.poly(teardrop(0, -R * 0.62, R * 0.6, -4, -H * 0.66, bend=-5), "$core", smooth=True, stroke="none")
    r.ellipse(0, -R * 0.5, R * 0.32, R * 0.26, "$heart", stroke="none")


def draw_simple(r, J, P):
    H = P["H"]
    part(r, J, "body")
    flame = [(-22, 0), (22, 0), (40, -12), (49, -34), (49, -60), (44, -88), (38, -122), (22, -94),
             (14, -122), (-2, -H), (-16, -120), (-22, -98), (-34, -106), (-46, -118), (-49, -86), (-50, -54),
             (-45, -26), (-35, -9)]
    r.poly(flame, "$flame")
    lit, dark = chord_split(flame, (-6, 2), (54, -70), least=6)
    if dark:
        r.poly(dark, "$flame.shade", stroke="none")
    core = [(-16, -7), (16, -7), (27, -22), (29, -44), (18, -68), (6, -104), (-3, -78), (-14, -92),
            (-26, -62), (-29, -38), (-25, -18)]
    part(r, J, "prop")
    r.poly(core, "$core", stroke="none")
    heart = [(-11, -11), (11, -11), (17, -22), (12, -36), (0, -48), (-12, -36), (-17, -22)]
    r.poly(heart, "$heart", stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body")
    outer = ("M 0 0 C 32 0 52 -20 50 -50 C 49 -72 38 -86 42 -112 C 30 -102 22 -94 19 -82 "
             "C 22 -106 14 -132 -2 -158 C -6 -138 -16 -120 -21 -103 C -26 -110 -34 -114 -43 -120 "
             "C -36 -100 -51 -82 -50 -54 C -50 -22 -30 0 0 0 Z")
    r.path(outer, "$flame")
    r.path("M 47 -62 C 51 -32 36 -6 6 -2 C 30 -14 42 -34 47 -62 Z", "$flame.shade", stroke="none")
    mid = ("M 0 -4 C 24 -4 39 -20 38 -44 C 38 -62 30 -74 33 -92 C 23 -84 17 -78 14 -70 "
           "C 15 -90 8 -108 -2 -126 C -6 -106 -14 -94 -18 -84 C -24 -89 -30 -93 -35 -96 "
           "C -30 -80 -40 -66 -38 -44 C -38 -20 -24 -4 0 -4 Z")
    part(r, J, "prop")
    r.path(mid, "$mid")
    inner = ("M 0 -8 C 16 -8 26 -20 26 -38 C 26 -56 13 -72 4 -96 C -1 -80 -11 -68 -19 -58 "
             "C -25 -50 -26 -42 -26 -36 C -26 -20 -16 -8 0 -8 Z")
    r.path(inner, "$core")
    r.path("M -15 -26 C -19 -38 -15 -50 -8 -58 C -11 -48 -12 -38 -9 -28 C -10 -25 -13 -24 -15 -26 Z",
           "$core.light", stroke="none")


COLOURS = {
    "rounded": {"flame": "#ff7a2e", "core": "#ffd23f", "heart": "#fff3dc", "line": "#5a2410"},
    "simple": {"flame": "#ff7a2e", "core": "#ffd23f", "heart": "#fff3dc", "line": "#9a4414"},
    "professional": {"flame": "#d6603a", "mid": "#e0943c", "core": "#e9c24e", "line": "#5a2618"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#ffb84a", "simple": "#ffb13a", "professional": "#f0b050"}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft blobby flame of three round tongues with a yellow teardrop core",
        "simple": "cut-card flame with straight sides, sharp tongue tips and a faceted yellow core",
        "professional": "slender realistic flame in red-orange, orange and yellow layers with licking tongues"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fire", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("lit", {"body": {"scale": 1.0}})
    r.state("low", {"body": {"scale": 0.55}})
    r.glow(J["glow"], P["glow_r"], GLOW[style], states=("lit",), rays=0, parent="body", z=-5, rest=True)
    r.data["description"] = (f"{style.capitalize()} fire, side view: {LOOK[style]}. States lit (glow; flicker "
                             "wavers it) / low (a small dying flame).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "fire"),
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
        sheet.save(os.path.join(a.out, f"fire-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
