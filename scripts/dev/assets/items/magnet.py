#!/usr/bin/env python3
"""Magnet in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the horseshoe magnet, one piece: a red U bar with silver pole tips) + grip
  (drawing-less, on the bend: where a hand holds it) + piece_1-3 (field marks at the poles: empty main drawings,
  drawing "on" for the attract state; ``ripple`` bobs them one after another);
- ``PROPS``: proportions per style (length bend -> tips, outer / inner bend radius, tip length);
- ``draw_<style>(r, P, F)``: that style's own shapes, drawn along the magnet (u from the bend to the pole tips,
  v across it, + = the lower-right arm) and turned by ``F`` to lean 40 degrees, poles up and right;
- ``build(style)``: skeleton + drawing + metadata + view + states (rest, attract), grounded with ``r.ground()``.

    python scripts/dev/assets/items/magnet.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/magnet.py --style simple --save

Holdable: asset.wear puts the ``grip`` part in the right hand (attach {"to": <person>}). Default motion ripple
(items row: the field marks bob in turn in the attract state). Light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, even, fillet, split_pieces, thick  # noqa: E402

META = dict(id="magnet", name="magnet", emoji="1F9F2", group="objects", subgroup="tool",
            tags=["magnet", "horseshoe magnet", "magnetic", "attract", "attraction", "pull", "physics", "science",
                  "tool", "holdable"], kind="object", template="object_rigid", drawn="side", main="bar", tier=1,
            aliases=["horseshoe magnet", "u magnet"])

SKELETON = {"body": (None, 0, "body"), "grip": ("body", 1, None), "piece_1": ("body", 2, None),
            "piece_2": ("body", 2, None), "piece_3": ("body", 2, None)}

ANGLE = 40.0
REAL_CM = 10.0

PROPS = {
    "rounded": {"L": 150, "Ro": 56, "Ri": 22, "T": 32, "rad": 9, "fw": 8, "fl": 22},
    "simple": {"L": 156, "Ro": 52, "Ri": 22, "T": 30, "rad": 3, "fw": 7, "fl": 22},
    "professional": {"L": 164, "Ro": 46, "Ri": 24, "T": 28, "rad": 2.5, "fw": 5, "fl": 20},
}

COLOURS = {
    "rounded": {"bar": "#e8443a", "metal": "#b8c4d2", "spark": "#ffd23f", "line": "#5a1410"},
    "simple": {"bar": "#e8443a", "metal": "#b8c4d2", "spark": "#ffd23f", "line": "#8c2a22"},
    "professional": {"bar": "#c94a3f", "metal": "#c4cad1", "spark": "#e2b843", "line": "#50201b"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Local (u along the magnet, v across it) -> rig px, turned to ANGLE (u points up and right)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [[round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)] for u, v in pts]

    def pt(self, u, v=0.0):
        return self([(u, v)])[0]


def arc(cu, cv, rad, a0, a1, n):
    """Points on a circle (local), degrees, a0 -> a1 inclusive."""
    return [(cu + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cv + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def hull_local(P, n_out=16, n_in=10):
    """The U (local): outer bend round u < Ro, straight arms out to the tips at u = L."""
    Ro, Ri, L = P["Ro"], P["Ri"], P["L"]
    A = Ro
    outer = arc(A, 0, Ro, 90, 270, n_out)
    inner = arc(A, 0, Ri, 270, 90, n_in)
    return [(L, Ro)] + outer + [(L, -Ro), (L, -Ri)] + inner + [(L, Ri)]


def tip_local(P, sign, rad):
    """One silver pole tip (local) on the arm at v sign."""
    Ro, Ri, L, T = P["Ro"], P["Ri"], P["L"], P["T"]
    a, b = sorted((sign * Ri, sign * Ro))
    return fillet([(L - T, a), (L, a), (L, b), (L - T, b)], [0, rad, rad, 0], 4)


def joints(P, F):
    Ro, Ri, L = P["Ro"], P["Ri"], P["L"]
    m = (Ro + Ri) / 2
    g = 0.5 * P["fl"] + 12
    return {"body": F.pt(Ro, 0), "grip": F.pt((Ro - Ri) / 2, 0),
            "piece_1": F.pt(L + g, -m), "piece_2": F.pt(L + g + 4, 0), "piece_3": F.pt(L + g, m)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def field(r, P, F, J):
    """Three field marks past the poles (pieces, drawn only in drawing "on"): a dash out of each pole and a
    curved one between them."""
    Ro, Ri, L, fl, fw = P["Ro"], P["Ri"], P["L"], P["fl"], P["fw"]
    m = (Ro + Ri) / 2
    g = 0.5 * fl + 12
    lines = {"piece_1": [(L + g - fl / 2, -m - 2), (L + g + fl / 2, -m - 9)],
             "piece_2": [(L + g + 4, -Ri * 0.55), (L + g + 10, 0), (L + g + 4, Ri * 0.55)],
             "piece_3": [(L + g - fl / 2, m + 2), (L + g + fl / 2, m + 9)]}
    for pid, pts in lines.items():
        part(r, J, pid)
        r.draw("on")
        r.poly(thick(F(pts), fw), "$spark")
        r.draw()


def draw_rounded(r, P, F, J):
    part(r, J, "body")
    hull = even(fillet(hull_local(P), [P["rad"] if i in (0, 18, 19, 31) else 0
                                       for i in range(len(hull_local(P)))], 5), 4)
    r.poly(F(hull), "$bar", smooth=True)
    Ro, Ri, L, T = P["Ro"], P["Ri"], P["L"], P["T"]
    mid = (Ri + Ro) * 0.5
    band = [(L - T - 6, mid)] + arc(Ro, 0, mid, 90, 140, 6) + arc(Ro, 0, Ro - 5, 140, 90, 6) + [(L - T - 6, Ro - 5)]
    r.poly(F(even(fillet(band, 4, 3), 3)), "$bar.shade", smooth=True, stroke="none")
    for s in (-1, 1):
        tp = tip_local(P, s, P["rad"])
        r.poly(F(even(tp, 3)), "$metal", smooth=True, stroke="none")
    r.poly(F(even(fillet([(L - T + 2, Ri + (Ro - Ri) * 0.5), (L - 6, Ri + (Ro - Ri) * 0.5), (L - 6, Ro - 5),
                          (L - T + 2, Ro - 5)], 3, 3), 2)), "$metal.shade", smooth=True, stroke="none")
    part(r, J, "grip")
    field(r, P, F, J)


def draw_simple(r, P, F, J):
    part(r, J, "body")
    hl = hull_local(P, n_out=8, n_in=4)
    rads = [P["rad"] if i in (0, 10, 11, 17) else 0 for i in range(len(hl))]
    hull = fillet(hl, rads, 3)
    r.poly(F(hull), "$bar")
    Ro, Ri, L, T = P["Ro"], P["Ri"], P["L"], P["T"]
    cut = Ri + (Ro - Ri) * 0.48
    win = [(-20, cut), (L + 20, cut), (L + 20, Ro + 20), (-20, Ro + 20)]
    for pc in split_pieces(clip(hull, win)):
        r.poly(F(pc), "$bar.shade", stroke="none")
    for s in (-1, 1):
        r.poly(F(tip_local(P, s, P["rad"])), "$metal", stroke="none")
    r.poly(F([(L - T, cut), (L - P["rad"], cut), (L, cut + 3), (L, Ro - 3), (L - P["rad"], Ro), (L - T, Ro)]),
           "$metal.shade", stroke="none")
    part(r, J, "grip")
    field(r, P, F, J)


def draw_professional(r, P, F, J):
    part(r, J, "body")
    hl = hull_local(P, n_out=20, n_in=14)
    hull = fillet(hl, [P["rad"] if i in (0, 22, 23, 39) else 0 for i in range(len(hl))], 3)
    r.poly(F(hull), "$bar")
    Ro, Ri, L, T = P["Ro"], P["Ri"], P["L"], P["T"]
    sh = Ro - (Ro - Ri) * 0.34
    shade = [(L - T, sh), (L - T, Ro - 1.2)] + arc(Ro, 0, Ro - 1.2, 90, 200, 12) + arc(Ro, 0, sh, 200, 90, 12)
    r.poly(F(shade), "$bar.shade", stroke="none")
    gl = [(Ro + 6, -Ri - (Ro - Ri) * 0.55), (L - T - 10, -Ri - (Ro - Ri) * 0.55),
          (L - T - 14, -Ri - (Ro - Ri) * 0.78), (Ro + 10, -Ri - (Ro - Ri) * 0.78)]
    r.poly(F(fillet(gl, 2.5, 3)), "$bar.light", stroke="none")
    for s in (-1, 1):
        r.poly(F(tip_local(P, s, P["rad"])), "$metal")
    r.poly(F([(L - T + 1, sh), (L - 1, sh), (L - 1, Ro - 1.2), (L - T + 1, Ro - 1.2)]), "$metal.shade",
           stroke="none")
    r.poly(F([(L - T + 4, -Ri - (Ro - Ri) * 0.55), (L - 4, -Ri - (Ro - Ri) * 0.55),
              (L - 5, -Ri - (Ro - Ri) * 0.78), (L - T + 5, -Ri - (Ro - Ri) * 0.78)]), "$metal.light", stroke="none")
    part(r, J, "grip")
    field(r, P, F, J)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    """One style of the magnet: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    F = Frame()
    J = joints(P, F)
    r = Rig("Magnet", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, P, F, J)
    r.view("side", {})
    pieces = ("piece_1", "piece_2", "piece_3")
    r.state("rest", {p: {"swap": "plain"} for p in pieces})
    r.state("attract", {p: {"swap": "on"} for p in pieces})
    r.ground()
    body = next(p for p in r.data["parts"] if p["id"] == "body")
    x0, y0, x1, y1 = bounds(body["shapes"])
    k = REAL_CM / P["L"]
    r.asset(size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 1.5})
    r.wear("hand_r", "centre", fit="held")
    look = {"rounded": "chunky toy", "simple": "crisp cut-card", "professional": "clean real-ratio"}
    r.data["description"] = (
        f"{style.capitalize()} {look[style]} horseshoe magnet leaning 40 degrees, poles up and right: a red U bar "
        "with silver pole tips; states rest and attract (three yellow field marks at the poles; ripple bobs them "
        "in turn). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "magnet"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"magnet-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
