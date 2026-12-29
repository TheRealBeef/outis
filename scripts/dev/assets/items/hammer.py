#!/usr/bin/env python3
""""hammer" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wooden handle, pivot at the grip end on the ground) + head (the steel head: another
  material sticking out of the handle's silhouette, its own part), the same in every style;
- ``PROPS``: per style the handle length / width and the head's thickness, face and claw reach;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + how a hand holds it (a drawing-less grip on the handle).

    python scripts/dev/assets/items/hammer.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/hammer.py --style simple --save

Side view of a claw hammer leaning at 45 degrees, grip end on the ground at the lower left, head at the upper
right across the handle: striking face up-left, curved claw down-right. Rounded = a chunky pill handle and one soft
rounded head hull with a fat horn claw, flat, underside in the shade tone; simple = cut-card tapered handle and a
straight-sided head with a faceted claw, one straight-chord shade; professional = slim real-ratio handle with a
flared grip, real head (flared face, narrow neck, smooth split claw), thin colour edges, shade + gloss streak.

Local coords: u along the handle from the grip end (0) to the top (L), v across it (+ = the lower-right side);
turned to 45 degrees and shifted so the grip end stands on y 0 and the box centre sits over x 0.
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

META = dict(id="hammer", name="hammer", emoji="1F528", group="objects", subgroup="tool",
            tags=["hammer", "tool", "build", "fix", "repair", "diy", "nail", "construction", "carpentry"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["claw hammer"])

SKELETON = {"body": (None, 0), "head": ("body", 1)}

ANGLE = 45.0
GRIP = 0.25  # of the handle: middle of its lower half

PROPS = {
    "rounded": {"L": 150, "T": 26, "Tg": 34, "Hh": 26, "Fv": 44, "Cv": 44, "nk": 4, "fl": 5, "ct": 16,
                "rad": 5, "rt": 6},
    "simple": {"L": 166, "T": 22, "Tg": 26, "Hh": 28, "Fv": 50, "Cv": 58, "nk": 4, "fl": 4, "ct": 16,
               "rad": 3, "rt": 0},
    "professional": {"L": 192, "T": 15, "Tg": 20, "Hh": 19, "Fv": 42, "Cv": 45, "nk": 3.5, "fl": 2.5, "ct": 12,
                     "rad": 2, "rt": 1.2},
}

COLOURS = {
    "rounded": {"wood": "#d08a45", "metal": "#b8c4d2", "line": "#5a3214"},
    "simple": {"wood": "#c98a4b", "metal": "#b8c4d2", "line": "#7a4f26"},
    "professional": {"wood": "#c08a56", "metal": "#a9b0b8", "line": "#4d3722"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE_H = 24.0


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE, then shifted by off."""

    def __init__(self, off=(0.0, 0.0)):
        a = math.radians(ANGLE)
        self.c, self.s, self.off = math.cos(a), math.sin(a), off

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s + self.off[0], 2), round(-u * self.s + v * self.c + self.off[1], 2)]
                for u, v in pts]


def rpath(pts, rads):
    """SVG path of a polygon with a rounded corner of rads[i] px at point i (quadratic curves)."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        rad = rads[i]

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rad, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.2f} {a[1]:.2f} Q {p1[0]:.2f} {p1[1]:.2f} {b[0]:.2f} {b[1]:.2f}")
    return " ".join(out) + " Z"


def bez(p0, c, p1, n):
    """n points of a quadratic curve p0 -> p1 (c the control), p0 left out."""
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in (i / n for i in range(1, n + 1))]


def head_outline(P, n=8):
    """The head (local), clockwise from the face's top corner: points + corner radii. n = samples per claw curve."""
    L, T, Hh, Fv, Cv, nk, fl, ct = (P[k] for k in ("L", "T", "Hh", "Fv", "Cv", "nk", "fl", "ct"))
    lo = L - Hh
    tip = (lo - ct, Cv)
    root_top = (L, T / 2 + 2)
    root_low = (lo, T / 2 + T * 0.45)
    top = bez(root_top, (L + 1, Cv * 0.92), tip, n)
    under = bez(tip, (lo + 2, Cv * 0.72), root_low, max(3, n - 2))
    pts = ([(L + fl, -Fv), (L, -Fv + nk * 2.2)] + [root_top] + top + under
           + [(lo, -Fv + nk * 2.2), (lo - fl, -Fv)])
    rads = [P["rad"], 0, 0] + [0] * (len(top) - 1) + [P["rt"]] + [0] * len(under) + [0, P["rad"]]
    return pts, rads


def handle_outline(P):
    """The handle (local): grip end (u 0, width Tg) up to the neck under the head (width T), into the head."""
    L, T, Tg, Hh = P["L"], P["T"], P["Tg"], P["Hh"]
    top = L - Hh * 0.5
    return [(0, -Tg / 2), (L * 0.32, -Tg / 2), (L - Hh - 6, -T / 2), (top, -T / 2),
            (top, T / 2), (L - Hh - 6, T / 2), (L * 0.32, Tg / 2), (0, Tg / 2)]


def rounded_head(P):
    """rounded's head (local, clockwise from the face's top corner): a short poll ending in a flared flat striking
    face (up-left), the eye over the handle, a tapering curled claw (down-right)."""
    L, T, Hh, Fv, Cv, nk, fl, ct = (P[k] for k in ("L", "T", "Hh", "Fv", "Cv", "nk", "fl", "ct"))
    lo = L - Hh
    tip = (lo - ct, Cv)
    root_top, root_low = (L, T / 2 + 2), (lo, T / 2 + 2)
    top = bez(root_top, (L + 2, Cv * 0.9), tip, 7)
    under = bez(tip, (lo + 6, Cv * 0.72), root_low, 5)
    collar = -Fv + 8
    pts = ([(L + fl, -Fv), (L + fl, collar), (L, collar + nk), root_top] + top + under
           + [(lo, collar + nk), (lo - fl, collar), (lo - fl, -Fv)])
    rads = [4, 3, 4, 6] + [6] * (len(top) - 1) + [P["rt"]] + [6] * (len(under) - 1) + [4, 4, 3, 4]
    return pts, rads


def draw_rounded(r, P, F):
    L, T, Tg, Hh, Fv = P["L"], P["T"], P["Tg"], P["Hh"], P["Fv"]
    r.part("body", F([(0, 0)])[0], parent=None, std="body", z=0)
    hp = handle_outline(P)
    r.path(rpath(F(hp), [Tg / 2 - 1, 8, 0, 0, 0, 0, 8, Tg / 2 - 1]), "$wood")
    r.path(rpath(F([(6, Tg / 2 * 0.25), (L * 0.32, Tg / 2 * 0.25), (L - Hh - 6, T / 2 * 0.25),
                    (L - Hh - 2, T / 2 * 0.25), (L - Hh - 2, T / 2 - 1), (L - Hh - 6, T / 2 - 1),
                    (L * 0.32, Tg / 2 - 1), (6, Tg / 2 - 1)]), [6, 6, 0, 0, 0, 0, 6, 6]), "$wood.shade",
           stroke="none")
    r.part("head", F([(L - Hh / 2, 0)])[0], parent="body", z=1)
    pts, rads = rounded_head(P)
    r.path(rpath(F(pts), rads), "$metal")
    lo = L - Hh
    r.path(rpath(F([(L + P["fl"] - 2, -Fv + 2), (L + P["fl"] - 2, -Fv + 6), (lo - P["fl"] + 2, -Fv + 6),
                    (lo - P["fl"] + 2, -Fv + 2)]), [2, 2, 2, 2]), "$metal.shade", stroke="none")
    band = [(lo + 2, -Fv + 13), (lo + Hh * 0.36, -Fv + 14), (lo + Hh * 0.36, T / 2 + 2), (lo + 2, T / 2 + 2)]
    r.path(rpath(F(band), [3, 3, 0, 0]), "$metal.shade", stroke="none")


def draw_simple(r, P, F):
    L, T, Tg, Hh = P["L"], P["T"], P["Tg"], P["Hh"]
    r.part("body", F([(0, 0)])[0], parent=None, std="body", z=0)
    hp = handle_outline(P)
    r.path(rpath(F(hp), [3, 2, 0, 0, 0, 0, 2, 3]), "$wood")
    inner = [(max(u, 1.5), v * 0.96) for u, v in hp]
    lit, dark = chord_split(inner, (0, Tg / 6), (L, T / 6), least=3)
    if dark:
        r.poly(F(dark), "$wood.shade", stroke="none")
    r.part("head", F([(L - Hh / 2, 0)])[0], parent="body", z=1)
    pts, rads = head_outline(P, n=4)
    r.path(rpath(F(pts), rads), "$metal")
    lo = L - Hh
    face = list(pts)
    face[0], face[-1] = (P["L"] + P["fl"] - 1.5, -P["Fv"] + 1.5), (lo - P["fl"] + 1.5, -P["Fv"] + 1.5)
    lit, dark = chord_split(face, (lo + Hh * 0.38, -P["Fv"] - 5), (lo + Hh * 0.1, P["Cv"] + 5), least=3)
    if dark:
        r.poly(F(dark), "$metal.shade", stroke="none")


def draw_professional(r, P, F):
    L, T, Tg, Hh, Fv = P["L"], P["T"], P["Tg"], P["Hh"], P["Fv"]
    r.part("body", F([(0, 0)])[0], parent=None, std="body", z=0)
    hp = handle_outline(P)
    r.path(rpath(F(hp), [4, 6, 0, 0, 0, 0, 6, 4]), "$wood")
    r.poly(F([(1.5, Tg / 2 * 0.3), (L * 0.32, Tg / 2 * 0.3), (L - Hh - 6, T / 2 * 0.3), (L - Hh, T / 2 * 0.3),
              (L - Hh, T / 2 - 0.8), (L - Hh - 6, T / 2 - 0.8), (L * 0.32, Tg / 2 - 0.8), (1.5, Tg / 2 - 0.8)]),
           "$wood.shade", stroke="none")
    r.poly(F([(14, -Tg / 2 + 2.2), (L * 0.42, -Tg / 2 + 2.6 + (Tg - T) * 0.12), (L * 0.42, -Tg / 2 + 4.6),
              (14, -Tg / 2 + 4.4)]), "$wood.light", stroke="none")
    r.part("head", F([(L - Hh / 2, 0)])[0], parent="body", z=1)
    pts, rads = head_outline(P, n=10)
    r.path(rpath(F(pts), rads), "$metal")
    lo = L - Hh
    r.poly(F([(lo + 0.8, -Fv + 2), (lo + Hh * 0.3, -Fv + P["nk"] * 2.2 + 1), (lo + Hh * 0.3, T / 2 + 6),
              (lo + 0.8, T / 2 + T * 0.45 - 0.6)]), "$metal.shade", stroke="none")
    r.poly(F([(L + P["fl"] - 0.8, -Fv + 0.8), (L - 0.6, -Fv + P["nk"] * 2.2 - 0.5),
              (lo + 0.6, -Fv + P["nk"] * 2.2 - 0.5), (lo - P["fl"] + 0.8, -Fv + 0.8)]), "$metal.shade",
           stroke="none")
    r.poly(F([(L - 0.8, -Fv + P["nk"] * 2.2 + 1), (L - 0.8, T / 2), (L - Hh * 0.28, T / 2),
              (L - Hh * 0.28, -Fv + P["nk"] * 2.2 + 1)]), "$metal.light", stroke="none")
    r.poly(F([(L - Hh * 0.12, -Fv + 13), (L - Hh * 0.12, -4), (L - Hh * 0.22, -5), (L - Hh * 0.22, -Fv + 14)]),
           "#ffffff", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky pill handle and a soft rounded head with a fat horn claw",
        "simple": "cut-card tapered handle and a straight-sided head with a faceted claw, one chord shade",
        "professional": "slim real-ratio handle, flared face and smooth claw, thin colour edges, gloss streak"}


def _make(style, off):
    r = Rig("Hammer", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, PROPS[style], Frame(off))
    return r


def build(style: str) -> Rig:
    probe = _make(style, (0.0, 0.0))
    probe.asset(style=style, size_cm={"h": SIZE_H}, **META)
    from src.gallery.visuals import rigs as RG
    x0, y0, x1, y1 = RG.bounds(RG.validate_rig(probe.data)[0])
    r = _make(style, (-(x0 + x1) / 2, -y1))
    r.asset(style=style, size_cm={"h": SIZE_H, "w": round(SIZE_H * (x1 - x0) / (y1 - y0), 1), "d": 3.2}, **META)
    P = PROPS[style]
    r.wear("hand_r", "centre", spot=Frame((-(x0 + x1) / 2, -y1))([((P["L"] - P["Hh"]) * GRIP, 0)])[0])
    r.data["description"] = (f"{style.capitalize()} claw hammer leaning at 45 degrees, grip end on the ground: "
                             f"{LOOK[style]}; light-brown wooden handle, grey steel head. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "hammer"),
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
        sheet.save(os.path.join(a.out, f"hammer-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
