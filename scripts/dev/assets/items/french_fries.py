#!/usr/bin/env python3
""""french fries" (a red paper carton with golden fries standing up out of it) in every style (rounded, simple,
professional) from one shared structure (the asset prompt, Manual/Agent/Guides/ Making assets).

- ``SKELETON``: body (root: the carton's front wall, on y 0) + carton_back (the back wall showing above the front
  rim's dip, behind everything) + fries_back (the back row, in the shade tone) + fries_front (the front row); the
  same in every style;
- ``PROPS``: per style the carton sizes and the fries (base x, top x, top y);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata. Default motion: pulse (food).

    python scripts/dev/assets/items/french_fries.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/french_fries.py --style simple --save

Rounded = one soft carton hull with a deep round dip, chunky soft-ended fries, a soft shade band down the carton's
right; simple = cut-card carton (straight sides, a notched rim), block fries with small corners, one straight-chord
shade; professional = a real carton (curved rim, slight flare), slim fries with a hard shade side, a shade strip and
a white gloss streak on the carton.

Rig coords: y down, ground at y 0, x 0 under the carton centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even, fillet, soft, spline  # noqa: E402

META = dict(id="french_fries", name="french fries", emoji="1F35F", group="food_drink", subgroup="food-prepared",
            tags=["french fries", "fries", "chips", "potato", "fast food", "snack", "carton", "side"], kind="food",
            template="object_rigid", drawn="side", main="box", tier=1,
            aliases=["fries", "chips", "potato fries", "frites"])

SKELETON = {"body": (None, 0), "carton_back": ("body", -3), "fries_back": ("body", -2), "fries_front": ("body", -1)}
HEIGHT_CM = 15

PROPS = {
    "rounded": {"bot": 31, "top": 50, "ty": -100, "dip": -76, "fry_w": 14, "base_y": -60,
                "back": [(-26, -36, -150), (-6, -8, -162), (14, 18, -156), (32, 42, -140)],
                "front": [(-34, -46, -128), (-16, -22, -146), (2, 4, -138), (20, 28, -147), (36, 50, -126)]},
    "simple": {"bot": 30, "top": 48, "ty": -100, "dip": -78, "fry_w": 13, "base_y": -60,
               "back": [(-26, -35, -150), (-6, -8, -162), (14, 18, -157), (31, 40, -140)],
               "front": [(-34, -45, -128), (-16, -21, -146), (2, 3, -138), (20, 27, -148), (35, 48, -126)]},
    "professional": {"bot": 29, "top": 46, "ty": -102, "dip": -82, "fry_w": 9, "base_y": -62,
                     "back": [(-30, -38, -144), (-18, -22, -156), (-4, -5, -164), (10, 12, -160), (24, 30, -150),
                              (34, 42, -136)],
                     "front": [(-36, -46, -124), (-24, -31, -140), (-10, -13, -150), (4, 5, -142), (16, 21, -152),
                               (28, 36, -138), (38, 48, -122)]},
}

COLOURS = {
    "rounded": {"box": "#e8443a", "fries": "#ffcc3a", "line": "#5a1410"},
    "simple": {"box": "#e8443a", "fries": "#ffd23f", "line": "#8f2a20"},
    "professional": {"box": "#c94a3f", "fries": "#e2b843", "line": "#50201a"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    rim = (P["ty"] + P["dip"]) / 2
    return {"body": (0, 0), "carton_back": (0, rim), "fries_back": (0, rim), "fries_front": (0, rim)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = pid if pid == "body" else None
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def fry_quad(P, bx, tx, ty):
    """A fry as a straight block from its hidden base (bx, base_y) to its top (tx, ty): four corners, top first."""
    by = P["base_y"]
    w = P["fry_w"] / 2
    dx, dy = tx - bx, ty - by
    d = math.hypot(dx, dy)
    nx, ny = -dy / d * w, dx / d * w
    return [(tx - nx, ty - ny), (tx + nx, ty + ny), (bx + nx, by + ny), (bx - nx, by - ny)]


def carton_corners(P):
    """The carton front wall's corner points (clockwise from the top left corner); the rim between the corners is
    added by each style."""
    return [(-P["top"], P["ty"]), (P["top"], P["ty"]), (P["bot"], 0), (-P["bot"], 0)]


def back_wall(P, inset):
    """The back wall seen above the front rim: the carton's top edge, down into the dip."""
    t, ty = P["top"] - inset, P["ty"] + 1
    return [(-t, ty), (t, ty), (t * 0.9, P["dip"] + 12), (-t * 0.9, P["dip"] + 12)]


def draw_rounded(r, J, P):
    part(r, J, "carton_back").poly(soft(back_wall(P, 2), 8, 24), "$box.shade", smooth=True)
    for pid, slot in (("fries_back", "$fries.shade"), ("fries_front", "$fries")):
        part(r, J, pid)
        for bx, tx, ty in P[pid.split("_")[1]]:
            r.poly(even(fillet(fry_quad(P, bx, tx, ty), [5, 5, 0, 0], 4), 3), slot, smooth=True)
    t, b, ty, dip = P["top"], P["bot"], P["ty"], P["dip"]
    pts = [(-t, ty - 2), (-t * 0.62, ty + 6), (-t * 0.3, dip + 3), (0, dip), (t * 0.3, dip + 3), (t * 0.62, ty + 6),
           (t, ty - 2), (b, 0), (-b, 0)]
    part(r, J, "body").poly(soft(pts, [8, 10, 14, 10, 14, 10, 8, 10, 10], 40), "$box", smooth=True)
    r.poly(soft([(t * 0.6, ty + 18), (t - 9, ty + 12), (b - 6, -6), (b * 0.55, -6)], 5, 20), "$box.shade",
           smooth=True, stroke="none")


def draw_simple(r, J, P):
    part(r, J, "carton_back").poly(fillet(back_wall(P, 2), 2, 2), "$box.shade")
    for pid, slot in (("fries_back", "$fries.shade"), ("fries_front", "$fries")):
        part(r, J, pid)
        for bx, tx, ty in P[pid.split("_")[1]]:
            r.poly(fillet(fry_quad(P, bx, tx, ty), [2, 2, 0, 0], 2), slot)
    t, b, ty, dip = P["top"], P["bot"], P["ty"], P["dip"]
    pts = [(-t, ty - 2), (-t * 0.4, dip), (t * 0.4, dip), (t, ty - 2), (b, 0), (-b, 0)]
    part(r, J, "body").poly(fillet(pts, [3, 3, 3, 3, 3, 3], 2), "$box")
    inner = [(-t + 4, ty + 2), (-t * 0.4 + 1, dip + 3), (t * 0.4 - 1, dip + 3), (t - 4, ty + 2), (b - 3, -3),
             (-b + 3, -3)]
    _, dark = chord_split(inner, (-b * 0.2, 0), (t + 4, ty + 50), least=6)
    r.poly(dark, "$box.shade", stroke="none")


def draw_professional(r, J, P):
    part(r, J, "carton_back").poly(fillet(back_wall(P, 1), 2, 2), "$box.shade")
    for pid, slot in (("fries_back", "$fries.shade"), ("fries_front", "$fries")):
        part(r, J, pid)
        for bx, tx, ty in P[pid.split("_")[1]]:
            q = fry_quad(P, bx, tx, ty)
            r.poly(fillet(q, [1.2, 1.2, 0, 0], 2), slot)
            if pid == "fries_front":
                (ax, ay), (bx2, by2), (cx, cy), (dx, dy) = q
                k = 0.36
                r.poly([(bx2 + (ax - bx2) * k, by2 + (ay - by2) * k + 1), (bx2, by2 + 1.2), (cx, cy),
                        (cx + (dx - cx) * k, cy + (dy - cy) * k)], "$fries.shade", stroke="none")
    t, b, ty, dip = P["top"], P["bot"], P["ty"], P["dip"]
    rim = spline([(-t, ty), (-t * 0.5, dip + 5), (0, dip), (t * 0.5, dip + 5), (t, ty)], per=6, closed=False)
    pts = rim + [(t - 1, ty + 4), (b, -1), (b - 1, 0), (-b + 1, 0), (-b, -1), (-t + 1, ty + 4)]
    part(r, J, "body").poly(fillet(pts, [0] * len(rim) + [1.5] * 6, 2), "$box")
    r.poly([(t * 0.55, ty + 10), (t - 3, ty + 5), (b - 2, -2), (b * 0.6, -2)], "$box.shade", stroke="none")
    r.poly([(-t * 0.7, dip + 2), (-t * 0.62, dip + 0.5), (-b * 0.7, -40), (-b * 0.76, -41)], "#ffffff",
           stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("French fries", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    tops = [ty for row in ("back", "front") for _, _, ty in P[row]]
    xs = [abs(tx) + P["fry_w"] / 2 for row in ("back", "front") for _, tx, _ in P[row]] + [P["top"]]
    top = min(tops) - P["fry_w"] / 2
    meta = dict(META)
    meta["size_cm"] = {"h": HEIGHT_CM, "w": round(HEIGHT_CM * 2 * max(xs) / -top, 1)}
    r.asset(style=style, **meta)
    look = {"rounded": "chunky soft", "simple": "crisp cut-card", "professional": "clean realistic"}[style]
    r.data["description"] = (f"{style.capitalize()} french fries, side view: {look} golden fries standing up out "
                             "of a red paper carton; default motion pulse.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "french_fries"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"french_fries-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
