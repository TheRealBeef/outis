#!/usr/bin/env python3
""""broom" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the straw bristle head, pivot at the middle of its foot on the floor) + handle (the
  wooden stick, another material sticking out of the bristles' silhouette, its own part, behind the bristles);
  the same in every style;
- ``PROPS``: per style the stick length / width, the bristle head's length, foot and neck width, foot teeth;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata (row motion sway: the broom rocks on its bristles, a sweep).

    python scripts/dev/assets/items/broom.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/broom.py --style simple --save

Side view of a straw broom leaning about 45 degrees like the emoji: the flared bristle fan on the floor at the
lower left, the stick running up to the right, two red stitched bands round the bristles' neck. Rounded = one soft
fan hull with a scalloped foot on a chunky pill stick, flat, the lower-right side in the shade tone; simple =
cut-card fan with a saw-tooth foot and a straight tapered stick, one straight-chord shade; professional = a
real-ratio corn broom (slim stick with a hang cap, fine fringed foot, strand creases), thin colour edges, shade
plus a gloss streak on the varnished stick.

Local coords: u along the broom from the bristle foot (0) to the stick's top (L), v across it (+ = the lower-right
side); turned to ANGLE, then r.ground() stands the lowest point on y 0 and centres x.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, fillet, shade_split, soft  # noqa: E402

META = dict(id="broom", name="broom", emoji="1F9F9", group="objects", subgroup="household",
            tags=["broom", "sweep", "sweeping", "clean", "cleaning", "chores", "housework", "witch", "besom"],
            kind="object", template="object_rigid", drawn="side", main="straw", tier=1,
            aliases=["besom", "sweeping brush"])

SKELETON = {"body": (None, 0), "handle": ("body", -1)}

ANGLE = 48.0
SKEW = 0.4
GRIP = 0.72  # of its length from the foot

PROPS = {
    "rounded": {"L": 205, "T": 15, "Lb": 84, "B": 86, "Wn": 15, "Wt": 11, "teeth": 4, "td": 6,
                "bands": ((0.62, 0.71), (0.78, 0.87))},
    "simple": {"L": 212, "T": 12, "Lb": 80, "B": 80, "Wn": 13, "Wt": 9, "teeth": 5, "td": 7,
               "bands": ((0.63, 0.71), (0.77, 0.85))},
    "professional": {"L": 228, "T": 8, "Lb": 78, "B": 70, "Wn": 10, "Wt": 6.5, "teeth": 9, "td": 3,
                     "bands": ((0.64, 0.69), (0.74, 0.79))},
}

COLOURS = {
    "rounded": {"straw": "#f0b040", "wood": "#c98a4b", "band": "#e8443a", "line": "#5a3a10"},
    "simple": {"straw": "#ffd23f", "wood": "#c98a4b", "band": "#e8443a", "line": "#8a6414"},
    "professional": {"straw": "#e2b843", "wood": "#975f3c", "band": "#c94a3f", "line": "#5a4416"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
REAL_LEN = 130.0


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v):
        return self([(u, v)])[0]


def fan_outline(P, foot):
    """The bristle head (local) as one closed outline: foot (+v -> -v), up the -v side, the cap, down the +v
    side."""
    Lb, B, Wn, Wt = P["Lb"], P["B"], P["Wn"], P["Wt"]
    side = [(Lb * 0.2, B * 0.4), (Lb * 0.42, Wn * 1.5), (Lb * 0.6, Wn), (Lb * 0.88, Wn), (Lb * 0.95, Wt),
            (Lb, Wt * 0.4)]
    up = [(u, -v) for u, v in side]
    down = [(u, v) for u, v in reversed(side)]
    return list(foot) + up + down


def toothed_foot(P, bulge=4.0):
    """The foot edge from +v to -v: ``teeth`` teeth (tips at the foot line, notches ``td`` up), slightly
    convex, cut on a slant (SKEW) so the splayed fan sits flatter on the floor."""
    B, n, td = P["B"], P["teeth"], P["td"]
    pts = []
    for i in range(n + 1):
        v = B / 2 - B * i / n
        k = 1 - (2 * v / B) ** 2
        pts.append((-bulge * k - SKEW * (B / 2 - v), v))
        if i < n:
            vm = B / 2 - B * (i + 0.5) / n
            km = 1 - (2 * vm / B) ** 2
            pts.append((td - bulge * km - SKEW * (B / 2 - vm), vm))
    return pts


def band_window(P, u0, u1):
    return [(P["Lb"] * u0, -P["B"]), (P["Lb"] * u1, -P["B"]), (P["Lb"] * u1, P["B"]), (P["Lb"] * u0, P["B"])]


def shrink(pts, k=0.92, du=0.0):
    """An outline pulled in towards the axis (v x k) and up (u + du): fills that stay inside the hull."""
    return [(u + du, v * k) for u, v in pts]


def stick(P, u0, cap=True):
    L, T = P["L"], P["T"]
    return [(u0, T / 2), (L - T * 0.5, T / 2), (L, T * 0.25), (L, -T * 0.25), (L - T * 0.5, -T / 2), (u0, -T / 2)]


def draw_rounded(r, P, F):
    L, T, Lb = P["L"], P["T"], P["Lb"]
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)
    hull = soft(fan_outline(P, toothed_foot(P, 3)), 5, count=60)
    r.poly(F(hull), "$straw", smooth=True)
    inner = shrink(soft(fan_outline(P, toothed_foot(P, 3)), 5, count=60), 0.86, 3)
    sh = clip(inner, [(-10, P["B"] * 0.2), (Lb * 0.95, P["Wn"] * 0.3), (Lb * 0.95, P["B"]), (-10, P["B"])])
    if sh:
        r.poly(F(sh), "$straw.shade", stroke="none")
    for u0, u1 in P["bands"]:
        b = clip(shrink(hull, 0.9), band_window(P, u0, u1))
        if b:
            r.poly(F(b), "$band", stroke="none")
    r.part("handle", F.pt(Lb * 0.7, 0), parent="body", z=-1)
    r.capsule(F.pt(Lb * 0.55, 0), F.pt(L - T / 2, 0), T / 2, fill="$wood")
    r.poly(F([(Lb * 0.9, T * 0.12), (L - T * 0.6, T * 0.12), (L - T * 0.6, T / 2 - 1.5), (Lb * 0.9, T / 2 - 1.5)]),
           "$wood.shade", stroke="none")


def draw_simple(r, P, F):
    L, T, Lb = P["L"], P["T"], P["Lb"]
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)
    outline = fan_outline(P, toothed_foot(P, 2))
    hull = fillet(outline, [0] * (2 * P["teeth"] + 1) + [3] * (len(outline) - 2 * P["teeth"] - 1), 3)
    r.poly(F(hull), "$straw")
    inner = shrink(outline, 0.9, 2)
    lit, dark = shade_split(inner, (-5, P["B"] * 0.12), (Lb, P["Wt"] * 0.1), least=3)
    if dark:
        r.poly(F(dark), "$straw.shade", stroke="none")
    for u0, u1 in P["bands"]:
        b = clip(shrink(outline, 0.86), band_window(P, u0, u1))
        if b:
            r.poly(F(b), "$band", stroke="none")
    r.part("handle", F.pt(Lb * 0.7, 0), parent="body", z=-1)
    sp = stick(P, Lb * 0.55)
    r.poly(F(fillet(sp, [0, 2, 2, 2, 2, 0], 3)), "$wood")
    lit, dark = shade_split([(Lb * 0.9, -T / 2 + 1), (L - 2, -T / 2 + 1), (L - 2, T / 2 - 1), (Lb * 0.9, T / 2 - 1)],
                            (Lb * 0.9, T * 0.1), (L, T * 0.1), least=2)
    if dark:
        r.poly(F(dark), "$wood.shade", stroke="none")


# ── professional: a real-ratio corn broom: slim varnished stick with a darker hang cap, a flat fan with a
# fine fringed foot, two narrow stitch bands; colour areas stroked (the renderer edges them), shade on the
# lower-right side, strand creases, a light tone and a white gloss streak on the stick ──

def draw_professional(r, P, F):
    L, T, Lb = P["L"], P["T"], P["Lb"]
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)
    outline = fan_outline(P, toothed_foot(P, 2))
    hull = fillet(outline, [0] * (2 * P["teeth"] + 1) + [2.5] * (len(outline) - 2 * P["teeth"] - 1), 3)
    r.poly(F(hull), "$straw")
    inner = shrink(outline, 0.93, 1.5)
    lit, dark = shade_split(inner, (-5, P["B"] * 0.24), (Lb, P["Wt"] * 0.3), least=2)
    if dark:
        r.poly(F(dark), "$straw.shade", stroke="none")
    for k in (-0.55, -0.2, 0.15):
        v0, v1 = P["Wn"] * k * 1.2, P["B"] / 2 * k * 1.1
        ue = P["td"] + 3 - SKEW * (P["B"] / 2 - v1)
        r.poly(F([(Lb * 0.56, v0 - 0.6), (Lb * 0.56, v0 + 0.6), (ue, v1 + 1.2), (ue, v1 - 1.2)]),
               "$straw.shade", stroke="none")
    r.poly(F([(Lb * 0.5, -P["Wn"] * 1.0), (Lb * 0.45, -P["Wn"] * 0.6), (Lb * 0.2, -P["B"] * 0.22),
              (Lb * 0.22, -P["B"] * 0.32)]), "$straw.light", stroke="none")
    for u0, u1 in P["bands"]:
        b = clip(outline, band_window(P, u0, u1))
        if b:
            r.poly(F(b), "$band")
    r.part("handle", F.pt(Lb * 0.7, 0), parent="body", z=-1)
    cap_u = L - 9
    r.poly(F(fillet(stick(P, Lb * 0.55), [0, 1.5, 1.5, 1.5, 1.5, 0], 3)), "$wood")
    r.poly(F([(Lb * 0.9, T * 0.15), (cap_u, T * 0.15), (cap_u, T / 2 - 0.6), (Lb * 0.9, T / 2 - 0.6)]),
           "$wood.shade", stroke="none")
    r.poly(F([(Lb * 1.1, -T * 0.32), (cap_u - 30, -T * 0.32), (cap_u - 30, -T * 0.1), (Lb * 1.1, -T * 0.1)]),
           "#ffffff", stroke="none")
    # hang cap at the top end
    r.poly(F(fillet([(cap_u, T / 2 + 0.6), (L - T * 0.4, T / 2 + 0.6), (L + 0.6, T * 0.25), (L + 0.6, -T * 0.25),
                     (L - T * 0.4, -T / 2 - 0.6), (cap_u, -T / 2 - 0.6)], [0, 1.5, 1.5, 1.5, 1.5, 0], 3)), "$band")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "one soft fan hull with a scalloped foot on a chunky pill stick",
        "simple": "cut-card fan with a saw-tooth foot on a straight stick, one chord shade",
        "professional": "real-ratio corn broom with a fringed foot, strand creases, thin colour edges, gloss on "
                        "the varnished stick"}


def build(style: str) -> Rig:
    r = Rig("Broom", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    F = Frame()
    DRAW[style](r, PROPS[style], F)
    r.part("grip", F.pt(PROPS[style]["L"] * GRIP, 0), parent="handle", z=0)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    h = round(REAL_LEN * math.sin(math.radians(ANGLE)) * 1.08, 1)
    r.asset(style=style, size_cm={"h": h, "w": round(h * (x1 - x0) / (y1 - y0), 1), "d": 8}, **META)
    r.wear("hand_r", "centre")
    r.data["description"] = (f"{style.capitalize()} straw broom leaning about 45 degrees, bristles on the floor at "
                             f"the lower left: {LOOK[style]}; straw-yellow bristles with two red stitched bands, "
                             f"brown wooden stick. Rocks on its bristles (sway) like a sweep. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "broom"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"broom-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
