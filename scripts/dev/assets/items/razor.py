#!/usr/bin/env python3
""""razor" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the handle with its yoke, pivot at the butt) + cartridge (the wide blade head across the
  handle's end) + foam (state-only lather on the cartridge, empty main drawing) + grip (drawing-less, mid-handle:
  the hand point), the same in every style;
- ``PROPS``: per style the length, handle / neck / yoke half widths, cartridge width and height;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/razor.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/razor.py --style simple --save

The blade face, leaning like the emoji: the butt at the lower left on the ground, the T of the cartridge up and
right. Local coords: u along the handle from the butt (0) to the cartridge's far edge (L), v across it (+ = lower
right). States clean / foam; own motion shake (items row).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="razor", name="razor", emoji="1FA92", group="objects", subgroup="household",
            tags=["razor", "shaver", "safety razor", "shave", "shaving", "blade", "beard", "hygiene", "bathroom",
                  "foam", "grooming"],
            kind="object", template="object_rigid", drawn="side", main="plastic", tier=2)

SKELETON = {"body": (None, 0, "body"), "cartridge": ("body", 1, None), "foam": ("cartridge", 1, None),
            "grip": ("body", 3, None)}

ANGLE = 45.0
REAL_L = 14.5

PROPS = {
    "rounded": {"L": 200, "Hw": 16, "Nw": 11, "Yw": 27, "W": 116, "Hd": 56},
    "simple": {"L": 205, "Hw": 14, "Nw": 9, "Yw": 25, "W": 104, "Hd": 50},
    "professional": {"L": 215, "Hw": 10.5, "Nw": 6, "Yw": 19, "W": 80, "Hd": 38},
}

COLOURS = {
    "rounded": {"plastic": "#3d8bff", "rubber": "#bfe3ff", "frame": "#66717f", "blade": "#e6ecf2",
                "strip": "#8fe0d8", "lather": "#ffffff", "suds": "#b9d8f2", "line": "#143468"},
    "simple": {"plastic": "#3d8bff", "rubber": "#bfe3ff", "frame": "#66717f", "blade": "#e6ecf2",
               "strip": "#8fe0d8", "lather": "#ffffff", "suds": "#b9d8f2", "line": "#23508f"},
    "professional": {"plastic": "#3a7cc4", "rubber": "#a9cdea", "frame": "#646d78", "blade": "#dde2e7",
                     "strip": "#9fd3cd", "lather": "#f6f8fa", "suds": "#c3d9ea", "line": "#1c3d60"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE (before r.ground() moves the whole drawing)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v):
        return self([(u, v)])[0]


def part(r, F, pid, u, v=0):
    parent, z, std = SKELETON[pid]
    return r.part(pid, F.pt(u, v), parent=parent, std=std, z=z)


def mirror(st):
    """Closed outline (local) from (u, half width) stations."""
    return [(u, -w) for u, w in st] + [(u, w) for u, w in reversed(st)]


def box(u0, u1, w, dv=0):
    return [(u0, dv - w), (u1, dv - w), (u1, dv + w), (u0, dv + w)]


def lift(blob, mid, d):
    """The lather's lit face: its handle-side edge (u < mid) drawn back by d, so a pale rim shows under it."""
    return [(u + d if u < mid else u, v) for u, v in blob]


def base(P):
    """u of the cartridge's near edge."""
    return P["L"] - P["Hd"]


def draw_rounded(r, P, F):
    L, Hw, Nw, Yw, W, Hd = (P[k] for k in ("L", "Hw", "Nw", "Yw", "W", "Hd"))
    b = base(P)
    part(r, F, "body", 0)
    st = [(0, Hw * 0.95), (b * 0.42, Hw), (b * 0.76, Nw), (b * 0.98, Yw), (b + 14, Yw)]
    r.poly(F(soft(mirror(st), [14, 30, 18, 10, 3, 3, 10, 18, 30, 14], 64)), "$plastic", smooth=True)
    r.capsule(F.pt(b * 0.17, 0), F.pt(b * 0.55, 0), Hw * 0.5, fill="$rubber", stroke="none")
    part(r, F, "cartridge", b + Hd / 2)
    r.poly(F(soft(box(b, L, W / 2), 17, 56)), "$frame", smooth=True)
    w = W / 2 - 13
    r.capsule(F.pt(L - 14, -w), F.pt(L - 14, w), 5.5, fill="$strip", stroke="none")
    for u in (b + 27, b + 13):
        r.capsule(F.pt(u, -w), F.pt(u, w), 3.6, fill="$blade", stroke="none")
    part(r, F, "foam", L - 8)
    r.draw("foam")
    blob = [(L - 24, -W * 0.47), (L - 2, -W * 0.56), (L + 15, -W * 0.42), (L + 15, -W * 0.22), (L + 27, -W * 0.05),
            (L + 22, W * 0.16), (L + 13, W * 0.26), (L + 16, W * 0.45), (L - 2, W * 0.57), (L - 24, W * 0.46),
            (L - 28, W * 0.3), (L - 19, W * 0.14), (L - 29, -W * 0.02), (L - 19, -W * 0.18), (L - 28, -W * 0.33)]
    r.poly(F(soft(blob, 9, 70)), "$suds", smooth=True)
    r.poly(F(soft(lift(blob, L - 10, 7), 8, 70)), "$lather", stroke="none", smooth=True)
    r.draw()


def draw_simple(r, P, F):
    L, Hw, Nw, Yw, W, Hd = (P[k] for k in ("L", "Hw", "Nw", "Yw", "W", "Hd"))
    b = base(P)
    part(r, F, "body", 0)
    st = [(0, Hw * 0.8), (b * 0.42, Hw), (b * 0.78, Nw), (b * 0.97, Yw), (b + 12, Yw)]
    r.poly(F(fillet(mirror(st), [4, 3, 3, 3, 0, 0, 3, 3, 3, 4], 3)), "$plastic")
    lit, dark = shade_split([(max(1.5, u), v * 0.92) for u, v in mirror(st)], (0, Hw * 0.35), (b + 12, Hw * 0.35),
                            least=3)
    if dark:
        r.poly(F(dark), "$plastic.shade", stroke="none")
    r.poly(F([(b * 0.14, -Hw * 0.45), (b * 0.56, -Hw * 0.45), (b * 0.6, -Hw * 0.05), (b * 0.56, Hw * 0.35),
              (b * 0.14, Hw * 0.35), (b * 0.1, -Hw * 0.05)]), "$rubber", stroke="none")
    part(r, F, "cartridge", b + Hd / 2)
    hull = [(b, -W * 0.44), (L, -W / 2), (L, W / 2), (b, W * 0.44)]
    r.poly(F(fillet(hull, 5, 3)), "$frame")
    lit, dark = shade_split([(b + 2, -W * 0.42), (L - 2, -W / 2 + 3), (L - 2, W / 2 - 3), (b + 2, W * 0.42)],
                            (b, W * 0.1), (L, W * 0.36), least=3)
    if dark:
        r.poly(F(dark), "$frame.shade", stroke="none")
    w = W / 2 - 9
    r.poly(F(box(L - 15, L - 6, w)), "$strip", stroke="none")
    for u in (b + 20, b + 8):
        r.poly(F(box(u, u + 6, w - 3)), "$blade", stroke="none")
    part(r, F, "foam", L - 8)
    r.draw("foam")
    blob = [(L - 22, -W * 0.5), (L + 4, -W * 0.56), (L + 15, -W * 0.36), (L + 11, -W * 0.2), (L + 25, -W * 0.02),
            (L + 19, W * 0.18), (L + 11, W * 0.26), (L + 13, W * 0.44), (L - 2, W * 0.57), (L - 22, W * 0.5),
            (L - 27, W * 0.3), (L - 19, W * 0.12), (L - 28, -W * 0.06), (L - 19, -W * 0.22), (L - 26, -W * 0.36)]
    r.poly(F(fillet(blob, 3, 3)), "$suds")
    r.poly(F(fillet(lift(blob, L - 10, 6), 3, 3)), "$lather", stroke="none")
    r.draw()


def draw_professional(r, P, F):
    L, Hw, Nw, Yw, W, Hd = (P[k] for k in ("L", "Hw", "Nw", "Yw", "W", "Hd"))
    b = base(P)
    part(r, F, "body", 0)
    top = [(0, 0), (2, -Hw * 0.62), (b * 0.12, -Hw * 0.88), (b * 0.36, -Hw), (b * 0.6, -Hw * 0.72),
           (b * 0.8, -Nw), (b * 0.9, -Nw * 1.25), (b * 0.98, -Yw)]
    edge = spline(top, per=5, closed=False)
    r.poly(F(edge + [(b + 8, -Yw), (b + 8, Yw)] + [(u, -v) for u, v in reversed(edge)]), "$plastic")
    low = [(u, -v) for u, v in edge if u > 3]
    r.poly(F([(u, v - 1) for u, v in low] + [(u, v * 0.45) for u, v in reversed(low)]), "$plastic.shade",
           stroke="none")
    grip = [(b * 0.08, 0), (b * 0.14, -Hw * 0.42), (b * 0.36, -Hw * 0.55), (b * 0.58, -Hw * 0.36), (b * 0.66, 0),
            (b * 0.58, Hw * 0.36), (b * 0.36, Hw * 0.55), (b * 0.14, Hw * 0.42)]
    r.poly(F(spline(grip, per=5, closed=True)), "$rubber")
    for k in range(4):
        r.poly(F(box(b * (0.2 + 0.1 * k), b * (0.2 + 0.1 * k) + 3, Hw * 0.32)), "$rubber.shade", stroke="none")
    r.poly(F([(b * 0.14, -Hw * 0.74), (b * 0.36, -Hw * 0.86), (b * 0.56, -Hw * 0.66), (b * 0.56, -Hw * 0.5),
              (b * 0.36, -Hw * 0.67), (b * 0.14, -Hw * 0.56)]), "#ffffff", stroke="none")
    part(r, F, "cartridge", b + Hd / 2)
    hull = [(b, -W * 0.46), (L - 7, -W / 2), (L, -W * 0.46), (L, W * 0.46), (L - 7, W / 2), (b, W * 0.46)]
    r.poly(F(fillet(hull, [5, 4, 4, 4, 4, 5], 4)), "$frame")
    r.poly(F(fillet(box(b + 1.2, b + 6.5, W * 0.46 - 3), 1.5, 3)), "$frame.shade", stroke="none")
    w = W / 2 - 6
    r.poly(F(fillet(box(L - 10, L - 3.5, w), 2, 3)), "$strip")
    for k in range(3):
        u = b + 9 + 6.6 * k
        r.poly(F(box(u, u + 3.8, w)), "$blade", stroke="none")
    part(r, F, "foam", L - 6)
    r.draw("foam")
    blob = [(L - 16, -W * 0.44), (L - 2, -W * 0.55), (L + 9, -W * 0.44), (L + 10, -W * 0.27), (L + 18, -W * 0.12),
            (L + 19, W * 0.06), (L + 11, W * 0.2), (L + 11, W * 0.38), (L + 2, W * 0.54), (L - 14, W * 0.47),
            (L - 19, W * 0.32), (L - 14, W * 0.16), (L - 21, 0), (L - 14, -W * 0.16), (L - 20, -W * 0.31)]
    r.poly(F(spline(blob, per=5, closed=True)), "$lather")
    sh = [(L + 7, W * 0.22), (L + 8, W * 0.38), (L, W * 0.49), (L - 12, W * 0.43), (L - 16, W * 0.32),
          (L - 8, W * 0.36), (L + 1, W * 0.32)]
    r.poly(F(spline(sh, per=4, closed=True)), "$suds", stroke="none")
    r.draw()


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky blue handle with a pale pill grip and a big soft slate cartridge with two fat blades",
        "simple": "a cut-card tapered blue handle with a faceted pale grip and a straight-sided slate cartridge "
                  "with two blades, chord shades",
        "professional": "a slim contoured blue handle with a ribbed pale grip and a real-ratio slate cartridge with "
                        "three steel blades, underside shade and a gloss streak"}


def _make(style):
    P, F = PROPS[style], Frame()
    r = Rig("Razor", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, F)
    part(r, F, "grip", P["L"] * 0.3)
    r.ground()
    return r


def build(style: str) -> Rig:
    r = _make(style)
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = REAL_L / PROPS["simple"]["L"]
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 2.5}, **META)
    r.view("side", {})
    r.state("clean", {"foam": {"swap": "plain"}})
    r.state("foam", {"foam": {"swap": "foam"}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} razor for shaving, blade face to the viewer, leaning at 45 degrees with the butt on "
        f"the ground and the cartridge up and right: {LOOK[style]}, a mint lubricating strip along the top. States "
        "clean / foam (white lather on the cartridge). Own motion shake. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "razor"),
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
        sheet.save(os.path.join(a.out, f"razor-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
