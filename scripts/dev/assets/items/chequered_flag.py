#!/usr/bin/env python3
"""Chequered flag in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the pole's foot on y 0: pole + knob) + prop (the chequered cloth, pivot on the pole
  at the cloth's top edge, behind the pole), the same in every style; the cloth sways (items-row motion ``sway``:
  the prop wavers and stretches about the pole, the pole rocks a little about its foot);
- ``PROPS``: proportions per style (pole height / width, cloth size, wave depth, squares across x down);
- ``draw_<style>(r, J, P)``: that style's own shapes, plus the ``limp`` drawing of the cloth (hanging down the
  pole);
- ``build(style)``: skeleton + drawing + metadata + view + states (flying / limp).

    python scripts/dev/assets/items/chequered_flag.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/chequered_flag.py --style simple --save

Styles differ by shape language: rounded = a thick pill pole with a big ball knob, one soft blob cloth with a
deep round wave and big squares (5 x 3); simple = a straight slim post with a faceted knob, a cloth cut in straight
facets (a mitred wave) with one straight-chord shade, 7 x 5 squares; professional = a slim silver pole with a
glossy ball, a smooth real-ratio cloth with shade bands in the wave troughs, 9 x 7 squares.
The cloth is a warped grid: each square is the same uv cell mapped through the style's wave, so the squares
follow the folds. Odd counts keep the four corners light (the rounded corners never cut a dark square).

Rig coords: y down, ground at y 0, the pole on the left, the cloth flying out to the right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, _shape_pts  # noqa: E402

META = dict(id="chequered_flag", name="chequered flag", emoji="1F3C1", group="flags", subgroup="flag",
            tags=["chequered flag", "checkered flag", "flag", "race", "racing", "finish", "finish line", "winner",
                  "motorsport", "chequered"],
            kind="prop", template="object_rigid", drawn="side", main="cloth", tier=1,
            aliases=["checkered flag", "racing flag", "finish flag", "chequer flag"])

# part id: (parent, std, z); the cloth hangs behind the pole (its edge tucks under it)
SKELETON = {"body": (None, "body", 0), "prop": ("body", "prop", -1)}

PROPS = {
    "rounded": {"H": 176, "pw": 11, "knob": 9, "W": 104, "CH": 66, "amp": 7, "cyc": 1.0, "droop": 6,
                "nx": 5, "ny": 3, "rad": 9},
    "simple": {"H": 180, "pw": 8, "knob": 7, "W": 108, "CH": 70, "amp": 6, "cyc": 1.0, "droop": 5,
               "nx": 7, "ny": 5, "rad": 2.5},
    "professional": {"H": 184, "pw": 6, "knob": 5.5, "W": 116, "CH": 76, "amp": 6, "cyc": 1.25, "droop": 4,
                     "nx": 9, "ny": 7, "rad": 1.5},
}
REAL_H = 120  # cm: a race marshal's flag on its stick


def joints(P):
    return {"body": (0, 0), "prop": (0, -P["H"] + P["knob"] + 2)}


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def flying(P, J):
    """(u, v) in [0, 1]^2 -> rig px: the cloth flying out to the right, a wave growing away from the pole, the
    free end a little shorter and sagging."""
    x0, y0 = J["prop"][0], J["prop"][1]
    W, CH, A, cyc, droop = P["W"], P["CH"], P["amp"], P["cyc"], P["droop"]

    def F(u, v):
        wave = A * math.sin(math.tau * cyc * u - 0.5) * min(1.0, u * 3.0)
        h = CH * (1 - 0.08 * u)
        return (round(x0 + u * W, 2), round(y0 + v * h + 0.04 * CH * u + wave + droop * u * u, 2))
    return F


def limp(P, J):
    """(u, v) -> rig px: the cloth hanging down the pole (u runs down, v out from the pole), a soft ripple."""
    x0, y0 = J["prop"][0], J["prop"][1]
    L, w, A = P["CH"] * 1.35, P["W"] * 0.4, P["amp"] * 0.6

    def F(u, v):
        ripple = A * math.sin(math.tau * 1.5 * u) * u
        return (round(x0 + v * w * (1 - 0.25 * u) + ripple * v, 2), round(y0 + u * L + 2 * v, 2))
    return F


def outline(F, k):
    """The cloth's boundary: k samples per unit edge, clockwise from the top at the pole."""
    s = [i / k for i in range(k)]
    return ([F(t, 0) for t in s] + [F(1, t) for t in s] + [F(1 - t, 1) for t in s] + [F(0, 1 - t) for t in s])


def cell(F, i, j, nx, ny, k):
    """One square (column i, row j) of an nx x ny chequer: its uv cell mapped through F, k samples per edge."""
    u0, u1, v0, v1 = i / nx, (i + 1) / nx, j / ny, (j + 1) / ny
    s = [t / k for t in range(k)]
    return ([F(u0 + (u1 - u0) * t, v0) for t in s] + [F(u1, v0 + (v1 - v0) * t) for t in s]
            + [F(u1 - (u1 - u0) * t, v1) for t in s] + [F(u0, v1 - (v1 - v0) * t) for t in s])


def dark_cells(nx, ny):
    """Columns x rows of the dark squares: odd counts keep the corners light."""
    return [(i, j) for j in range(ny) for i in range(nx) if (i + j) % 2]


def chequer(r, F, P, k, smooth, rad, flip=False):
    """The cloth: a light hull, then the dark squares (stroke none) on it."""
    nx, ny = (P["nx"], max(3, P["ny"] - 2)) if flip else (P["nx"], P["ny"])
    hull = outline(F, k * max(nx, ny))
    if smooth:
        r.poly(even(fillet(hull, rad, 4), 2.5), "$cloth", smooth=True)
    else:
        r.poly(fillet(hull, rad, 3), "$cloth")
    for i, j in dark_cells(nx, ny):
        r.poly(cell(F, i, j, nx, ny, k), "$check", stroke="none")
    return hull


def draw_rounded(r, J, P):
    H, pw, kn = P["H"], P["pw"], P["knob"]
    part(r, J, "body")
    r.capsule((0, -H + kn), (0, -pw / 2), pw / 2, fill="$pole")
    r.circle(0, -H, kn, fill="$knob")
    part(r, J, "prop")
    chequer(r, flying(P, J), P, 6, True, P["rad"])
    r.draw("limp")
    chequer(r, limp(P, J), P, 6, True, P["rad"], flip=True)
    r.draw()


def draw_simple(r, J, P):
    H, pw, kn = P["H"], P["pw"], P["knob"]
    part(r, J, "body")
    r.rect(-pw / 2, -H + kn - 2, pw, H - kn + 2, "$pole", r=1.2)
    r.poly([(kn * math.cos(a), -H + kn * math.sin(a)) for a in (math.tau * (i + 0.5) / 8 for i in range(8))],
           "$knob")
    part(r, J, "prop")
    for name, F, flip in (("", flying(P, J), False), ("limp", limp(P, J), True)):
        if name:
            r.draw(name)
        nx, ny = (P["nx"], max(3, P["ny"] - 2)) if flip else (P["nx"], P["ny"])
        hull = fillet(outline(F, 2 * max(nx, ny)), P["rad"], 2)
        r.poly(hull, "$cloth")
        a, b = (F(0.35, 1.25), F(1.25, 0.45)) if not flip else (F(1.25, 0.2), F(0.45, 1.25))
        _, dark = chord_split(hull, a, b, least=5)
        if dark:
            r.poly(dark, "$cloth.shade", stroke="none")
        for i, j in dark_cells(nx, ny):
            r.poly(cell(F, i, j, nx, ny, 2), "$check", stroke="none")
    r.draw()


def _trough_bands(r, F, P):
    """Thin $cloth.shade bands where the wave turns away from the light (stroke none, on the light squares)."""
    cyc = P["cyc"]
    for n in range(4):
        uc = (n + 0.75 + 0.5 / math.tau) / cyc
        if not 0.15 < uc < 0.95:
            continue
        u0, u1 = uc - 0.05, uc + 0.06
        top = [F(u0 + (u1 - u0) * t / 6, 0.02) for t in range(7)]
        right = [F(u1, 0.02 + 0.96 * t / 12) for t in range(1, 13)]
        bottom = [F(u1 - (u1 - u0) * t / 6, 0.98) for t in range(1, 7)]
        left = [F(u0, 0.98 - 0.96 * t / 12) for t in range(1, 12)]
        pts = top + right + bottom + left
        r.poly(pts, "$cloth.shade", stroke="none")


def draw_professional(r, J, P):
    H, pw, kn = P["H"], P["pw"], P["knob"]
    part(r, J, "body")
    r.rect(-pw / 2, -H + kn - 1, pw, H - kn + 1, "$pole", r=1.0)
    r.rect(pw / 2 - 2.6, -H + kn + 4, 2.6, H - kn - 6, "$pole.shade", stroke="none")
    r.circle(0, -H, kn, fill="$knob")
    r.poly([(-kn * 0.55, -H - kn * 0.35), (-kn * 0.1, -H - kn * 0.75), (kn * 0.1, -H - kn * 0.6),
            (-kn * 0.45, -H - kn * 0.1)], "$knob.light", stroke="none", smooth=True)
    part(r, J, "prop")
    for name, F, flip in (("", flying(P, J), False), ("limp", limp(P, J), True)):
        if name:
            r.draw(name)
        nx, ny = (P["nx"], max(3, P["ny"] - 2)) if flip else (P["nx"], P["ny"])
        hull = outline(F, 6 * max(nx, ny))
        r.poly(even(fillet(hull, P["rad"], 3), 2.0), "$cloth", smooth=True)
        if not flip:
            _trough_bands(r, F, P)
        for i, j in dark_cells(nx, ny):
            r.poly(cell(F, i, j, nx, ny, 5), "$check", stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"cloth": "#ffffff", "check": "#33373e", "pole": "#555a63", "knob": "#b8c4d2", "line": "#1e2127"},
    "simple": {"cloth": "#f6f7f9", "check": "#383c44", "pole": "#5a606b", "knob": "#b8c4d2", "line": "#2e323a"},
    "professional": {"cloth": "#f4f5f7", "check": "#2b2f36", "pole": "#c4cad1", "knob": "#c4cad1",
                     "line": "#262b33"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a thick pill pole with a big ball knob, one soft blob cloth with a deep round wave, big squares",
        "simple": "a straight slim post with a faceted knob, a cloth cut in straight facets with one chord shade",
        "professional": "a slim silver pole with a glossy ball, a smooth real-ratio cloth with shade bands in the "
                        "wave troughs"}


def build(style: str) -> Rig:
    """One style of the chequered flag: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Chequered flag", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=dict(COLOURS[style]))
    DRAW[style](r, J, P)
    r.ground()
    pts = [q for p in r.data["parts"] for q in _shape_pts(p.get("shapes") or [])]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    k = REAL_H / (max(ys) - min(ys))
    r.asset(style=style, size_cm={"h": REAL_H, "w": round((max(xs) - min(xs)) * k)}, **META)
    r.view("side", {})
    r.state("flying", {"prop": {"swap": "plain"}})
    r.state("limp", {"prop": {"swap": "limp"}})
    r.data["description"] = (f"{style.capitalize()} chequered (racing finish) flag on a pole, side view, the black "
                             f"and white chequered cloth flying out to the right: {LOOK[style]}; states flying / "
                             f"limp (hanging down the pole); sway = the cloth wavers about the pole.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "chequered_flag"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"chequered_flag-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
