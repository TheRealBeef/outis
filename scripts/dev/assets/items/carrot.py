#!/usr/bin/env python3
""""carrot" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the orange root; pivot at the tip on the ground) + prop (the leafy top, sways from the
  crown), the same in every style;
- ``PROPS``: per style the root's length / thickness, crown cap and the leaves' length / width / spread;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/carrot.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/carrot.py --style simple --save

Side view of a carrot lying tilted, tip down on the ground at the left, crown up at the right with the green top
fanning out beyond it. Rounded = one chunky soft cone hull, soft shade band underneath, round ridge ticks, three
bean leaves; simple = cut-card cone (straight sides, chamfered crown), one straight-chord shade, kite leaves with
notched edges; professional = slim real-ratio root with ring creases, shade + gloss streak, lobed fronds on stalks.

Local coords: u along the root from the tip (0) to the crown (L), v across it (+ = the lower-right side); turned
to ANGLE and shifted so the tip stands on y 0 and the box centre sits over x 0.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="carrot", name="carrot", emoji="1F955", group="food_drink", subgroup="food-vegetable",
            tags=["carrot", "vegetable", "food", "orange", "healthy", "garden", "rabbit"], kind="food",
            template="object_rigid", drawn="side", main="orange", tier=1)

# part id: (parent, z); the leafy top hangs behind the crown so its stalk roots hide in the root
SKELETON = {"body": (None, 0), "prop": ("body", -1), "leaf_near": ("prop", -2), "leaf_far": ("prop", -3)}
LEAVES = (("prop", 1, "$green", 1.0), ("leaf_near", 2, "$green", 0.88), ("leaf_far", 0, "$green.shade", 0.84))

ANGLE = 38.0
ROOT_CM = 17.0

PROPS = {
    "rounded": {"L": 128, "T": 54, "cap": 0.42, "bow": 0.72, "G": 66, "gw": 0.3, "fan": (-54, -10, 34)},
    "simple": {"L": 140, "T": 44, "cap": 0.3, "bow": 0.8, "G": 66, "gw": 0.3, "fan": (-50, -8, 32)},
    "professional": {"L": 160, "T": 34, "cap": 0.28, "bow": 0.85, "G": 78, "gw": 0.3, "fan": (-44, -8, 26)},
}

COLOURS = {
    "rounded": {"orange": "#ff7a2e", "green": "#5cc46a", "line": "#5a2410"},
    "simple": {"orange": "#ff9a2e", "green": "#5cc46a", "line": "#9a4a0e"},
    "professional": {"orange": "#d9843a", "green": "#4e9a58", "line": "#573517"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE, then shifted by off."""

    def __init__(self, off=(0.0, 0.0)):
        a = math.radians(ANGLE)
        self.c, self.s, self.off = math.cos(a), math.sin(a), off

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s + self.off[0], 2), round(-u * self.s + v * self.c + self.off[1], 2)]
                for u, v in pts]


def half(P, u):
    """Half-width of the root at u: a bowed cone from the tip to the crown cap's start, then the cap's ellipse."""
    L, T = P["L"], P["T"]
    cu = L - P["cap"] * T
    if u <= cu:
        return T / 2 * (max(u, 0.0) / cu) ** P["bow"]
    t = min(1.0, (u - cu) / (L - cu))
    return T / 2 * math.sqrt(max(0.0, 1 - t * t))


def root_pts(P, n=28, tip=0.0):
    """Root outline (local), clockwise: the upper side from the tip to the crown, round the cap, back below."""
    L, T = P["L"], P["T"]
    cu = L - P["cap"] * T
    us = [tip + (cu - tip) * (i / n) ** 1.0 for i in range(n + 1)]
    cap = [cu + (L - cu) * math.sin(math.pi / 2 * j / 8) for j in range(1, 9)]
    upper = [(u, -half(P, u)) for u in us + cap]
    lower = [(u, half(P, u)) for u in reversed(us[1:] + cap[:-1])]
    return upper + lower


def leaf_at(P, deg, length=1.0, width=1.0):
    """Leaf frame: (u, v) of a point s along / w across a leaf growing from the crown at deg off the axis."""
    L, G = P["L"], P["G"] * length
    base = (L - P["cap"] * P["T"] * 0.6, 0.0)
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    gw = P["gw"] * G * width

    def at(s, w):
        return (base[0] + s * G * ca - w * gw * sa, base[1] + s * G * sa + w * gw * ca)
    return at


def part(r, F, pid, at):
    parent, z = SKELETON[pid]
    return r.part(pid, F([at])[0], parent=parent, std=pid if pid in ("body", "prop") else None, z=z)


def crown(P):
    return (P["L"] - P["cap"] * P["T"] * 0.6, 0.0)


def draw_rounded(r, P, F):
    L = P["L"]
    part(r, F, "body", (0, 0))
    r.poly(F(root_pts(P, tip=0)), "$orange", smooth=True)
    band = [(u, half(P, u) - 1.5) for u in [L * f for f in (0.18, 0.35, 0.55, 0.72, 0.86)]]
    inner = [(u, half(P, u) * (0.45 + 0.2 * (1 - math.sin(math.pi * k / 4)))) for k, u in
             enumerate(reversed([L * f for f in (0.18, 0.35, 0.55, 0.72, 0.86)]))]
    r.poly(F(band + inner), "$orange.shade", smooth=True, stroke="none")
    for f, k in ((0.3, 0.5), (0.52, 0.55), (0.72, 0.5)):
        u = L * f
        hw = half(P, u)
        a, b = F([(u, -hw * 0.15), (u + 3, -hw * k - 0.05 * hw)])
        r.capsule(a, b, 2.6, fill="$orange.shade", stroke="none")
    for pid, i, slot, ln in LEAVES:
        part(r, F, pid, crown(P))
        at = leaf_at(P, P["fan"][i], ln)
        pts = [at(0, -0.25), at(0.3, -0.85), at(0.62, -0.95), at(0.9, -0.55), at(1, 0), at(0.9, 0.55),
               at(0.62, 0.95), at(0.3, 0.85), at(0, 0.25)]
        r.poly(F(pts), slot, smooth=True)


def draw_simple(r, P, F):
    L, T = P["L"], P["T"]
    cu = L - P["cap"] * T
    us = [2, L * 0.3, L * 0.6, cu]
    k = T * 0.14
    face = ([(0, 0)] + [(u, -half(P, u)) for u in us[1:]] + [(L - k, -T / 2 + k * 0.6), (L, -T / 4), (L, T / 4),
            (L - k, T / 2 - k * 0.6)] + [(u, half(P, u)) for u in reversed(us[1:])])
    part(r, F, "body", (0, 0))
    r.poly(F(face), "$orange")
    lit, dark = chord_split(face, (0, T * 0.04), (L, T * 0.16), least=3)
    if dark:
        r.poly(F(dark), "$orange.shade", stroke="none")
    for f, kk in ((0.32, 0.55), (0.55, 0.6), (0.76, 0.55)):
        u = L * f
        hw = half(P, u)
        r.poly(F([(u, -hw * 0.12), (u + 3.5, -hw * 0.12), (u + 3.5, -hw * kk), (u, -hw * kk)]), "$orange.shade",
               stroke="none")
    for pid, i, slot, ln in LEAVES:
        part(r, F, pid, crown(P))
        at = leaf_at(P, P["fan"][i], ln)
        pts = [at(0, -0.22), at(0.38, -0.9), at(0.5, -0.45), at(0.72, -0.75), at(1, 0), at(0.72, 0.75),
               at(0.5, 0.45), at(0.38, 0.9), at(0, 0.22)]
        r.poly(F(pts), slot)


def draw_professional(r, P, F):
    L = P["L"]
    part(r, F, "body", (0, 0))
    r.poly(F(root_pts(P, n=34, tip=0)), "$orange", smooth=True)
    us = [L * f for f in (0.1, 0.3, 0.5, 0.7, 0.86, 0.93)]
    r.poly(F([(u, half(P, u) * 0.3) for u in us] + [(u, half(P, u) - 0.6) for u in reversed(us)]),
           "$orange.shade", smooth=True, stroke="none")
    us2 = [L * f for f in (0.28, 0.45, 0.62, 0.78, 0.86)]
    r.poly(F([(u, -half(P, u) + 1.6) for u in us2] + [(u, -half(P, u) * 0.4) for u in reversed(us2)]),
           "$orange.light", smooth=True, stroke="none")
    r.poly(F([(L * 0.5, -half(P, L * 0.5) * 0.66), (L * 0.8, -half(P, L * 0.8) * 0.72),
              (L * 0.8, -half(P, L * 0.8) * 0.56), (L * 0.5, -half(P, L * 0.5) * 0.52)]), "#ffffff",
           smooth=True, stroke="none")
    for f, s in ((0.24, 0.7), (0.4, 0.8), (0.57, 0.6), (0.73, 0.75)):
        u = L * f
        hw = half(P, u)
        r.poly(F([(u - 1.6, -hw * 0.1), (u + 1.6, -hw * 0.1), (u + 0.6, hw * s), (u - 0.6, hw * s)]),
               "$orange.shade", stroke="none")
    for pid, i, slot, ln in LEAVES:
        part(r, F, pid, crown(P))
        at = leaf_at(P, P["fan"][i], ln)
        pts = [at(0, -0.1), at(0.35, -0.12), at(0.42, -0.7), at(0.52, -0.35), at(0.62, -0.9), at(0.72, -0.4),
               at(0.84, -0.75), at(1, 0), at(0.84, 0.75), at(0.72, 0.4), at(0.62, 0.9), at(0.52, 0.35),
               at(0.42, 0.7), at(0.35, 0.12), at(0, 0.1)]
        r.poly(F(pts), slot, smooth=True)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def _make(style, off):
    P = PROPS[style]
    r = Rig("Carrot", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, Frame(off))
    return r


def build(style: str) -> Rig:
    probe = _make(style, (0.0, 0.0))
    probe.asset(style=style, size_cm={"h": 20}, **META)
    from src.gallery.visuals import rigs as RG
    x0, y0, x1, y1 = RG.bounds(RG.validate_rig(probe.data)[0])
    r = _make(style, (-(x0 + x1) / 2, -y1))
    meta = dict(META)
    meta["size_cm"] = {"h": 16.5, "w": 19.6, "d": 3.5}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}
    r.data["description"] = (f"{style.capitalize()} {look[style]} carrot lying tilted, tip down on the ground at the "
                             "left, crown up at the right: orange root with ridges, green leafy top (sways).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "carrot"),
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
        sheet.save(os.path.join(a.out, f"carrot-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
