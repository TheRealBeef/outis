#!/usr/bin/env python3
"""Electric plug in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root: the plug housing + strain relief, one hull) + prongs (two brass blades out of the front
  face, another material) + cord (the cable out of the back, trailing on the ground) + spark (drawn only in state
  spark) + grip (drawing-less hand point on the housing), the same in every style;
- ``PROPS``: proportions per style (housing, relief, prongs, cord);
- ``draw_<style>(r, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states rest / spark.

    python scripts/dev/assets/items/electric_plug.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/electric_plug.py --style simple --save

Side view of a two-pin plug leaning about 35 degrees, the prongs (working end) up on the right, the housing's
back corner on the ground and the cord trailing off to the left along the ground. Rounded = one soft chunky hull,
fat soft prongs, flat; simple = a straight-sided block with a tapered relief, small corners, one straight-chord
shade; professional = real-ratio housing with grip ridges, blades with their holes, thin colour edges, hard shade
and a gloss streak.

Rig coords: y down, ground at y 0, x 0 under the drawing's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, ellipse_points, fillet, ribbon, shade_split, soft, spline  # noqa: E402

META = dict(id="electric_plug", name="electric plug", emoji="1F50C", group="objects", subgroup="computer",
            tags=["plug", "electric plug", "power", "cable", "cord", "socket", "electricity", "charge", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="housing", tier=1,
            aliases=["power plug", "mains plug"])
HOUSING_CM = 4.0
LEAN = 35.0

SKELETON = {"body": (None, 0, "body"), "cord": ("body", -2, None), "prongs": ("body", -1, "prop"),
            "spark": ("body", 3, None), "grip": ("body", 0, None)}

PROPS = {
    "rounded": {"housing": (46, 34), "relief": (26, 22, 10), "prongs": (36, 14, 20), "cord": 15, "rad": 14},
    "simple": {"housing": (46, 32), "relief": (28, 20, 8.5), "prongs": (38, 12, 18), "cord": 12, "rad": 4},
    "professional": {"housing": (46, 30), "relief": (32, 17, 6.5), "prongs": (40, 8, 16), "cord": 8, "rad": 5},
}

COLOURS = {
    "rounded": {"housing": "#7a8394", "cord": "#7a8394", "prong": "#f0b040", "spark": "#ffd23f",
                "line": "#2f3540"},
    "simple": {"housing": "#737b89", "cord": "#737b89", "prong": "#ffd23f", "spark": "#ffd23f",
               "line": "#454c58"},
    "professional": {"housing": "#5a5f68", "cord": "#5a5f68", "prong": "#d9b450", "spark": "#e2b843",
                     "line": "#2c3036"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
A = math.radians(-LEAN)


def T(u, v):
    """Axis frame -> rig px (before r.ground())."""
    return (round(u * math.cos(A) - v * math.sin(A), 2), round(u * math.sin(A) + v * math.cos(A), 2))


def TP(pts):
    return [T(u, v) for u, v in pts]


def part(r, pid, joint):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(joint), parent=parent, std=std, z=z)


def hull_pts(P):
    """Housing + strain relief, one outline in the axis frame (front face at +hl)."""
    hl, hh = P["housing"]
    rl, r0, r1 = P["relief"]
    return [(hl, -hh), (hl, hh), (-hl, hh), (-hl - rl * 0.35, r0), (-hl - rl, r1), (-hl - rl, -r1),
            (-hl - rl * 0.35, -r0), (-hl, -hh)]


def prong_pts(P, v):
    hl, _ = P["housing"]
    pl, pt, _ = P["prongs"]
    return [(hl - 12, v - pt / 2), (hl + pl, v - pt / 2), (hl + pl, v + pt / 2), (hl - 12, v + pt / 2)]


def cord_centre(P):
    """The cable: out of the relief end, bending down to the ground and trailing off to the left (rig px)."""
    hl, hh = P["housing"]
    rl = P["relief"][0]
    ex, ey = T(-hl - rl + 4, 0)
    ground = max(y for _, y in TP(hull_pts(P)))
    gy = ground - P["cord"] / 2
    bx, by = T(-hl - rl - 6, 0)
    ctrl = [(ex, ey), (bx, min(by, gy - 1)), (bx - 16, gy), (bx - 44, gy), (bx - 72, gy)]
    return spline(ctrl, per=6, closed=False)


def spark_pts(P, k=1.0):
    """A small star burst just past the prong tips (state spark)."""
    hl, _ = P["housing"]
    pl = P["prongs"][0]
    cu, cv = hl + pl + 22 * k, 0
    out = []
    for i in range(12):
        rr = (15 if i % 2 == 0 else 6) * k
        a = math.tau * i / 12 + 0.2
        out.append((cu + rr * math.cos(a), cv + rr * math.sin(a)))
    return TP(out)


def skeleton(r, P):
    """Joints (shared): body at the housing centre, prongs at the face, cord at the relief end."""
    hl, _ = P["housing"]
    rl = P["relief"][0]
    return {"body": T(0, 0), "prongs": T(hl, 0), "cord": T(-hl - rl, 0), "spark": T(hl + P["prongs"][0] + 22, 0),
            "grip": T(-hl * 0.2, 0)}


def draw_rounded(r, J, P):
    part(r, "body", J["body"])
    r.poly(TP(soft(hull_pts(P), [P["rad"], P["rad"], 16, 8, 5, 5, 8, 16], 30)), "$housing", smooth=True)
    part(r, "grip", J["grip"])
    part(r, "prongs", J["prongs"])
    s = P["prongs"][2]
    r.poly(TP(soft(prong_pts(P, -s), [0, 5, 5, 0], 16)), "$prong.shade", smooth=True)
    r.poly(TP(soft(prong_pts(P, s), [0, 5, 5, 0], 16)), "$prong", smooth=True)
    part(r, "cord", J["cord"])
    r.poly(ribbon(cord_centre(P), P["cord"], P["cord"]), "$cord", smooth=True)


def draw_simple(r, J, P):
    part(r, "body", J["body"])
    hull = TP(fillet(hull_pts(P), P["rad"], 3))
    r.poly(hull, "$housing")
    hl, hh = P["housing"]
    _, dark = shade_split(hull, T(-hl - 40, hh * 0.35), T(hl + 10, hh * 0.05), least=6)
    if dark:
        r.poly(dark, "$housing.shade", stroke="none")
    part(r, "grip", J["grip"])
    part(r, "prongs", J["prongs"])
    s = P["prongs"][2]
    for v in (-s, s):
        r.poly(TP(fillet(prong_pts(P, v), [0, 2, 2, 0], 2)), "$prong")
    part(r, "cord", J["cord"])
    cc = cord_centre(P)
    r.poly(ribbon(cc[::3] + [cc[-1]], P["cord"], P["cord"]), "$cord")


def draw_professional(r, J, P):
    hl, hh = P["housing"]
    rl, r0, r1 = P["relief"]
    part(r, "body", J["body"])
    pts = [(hl, -hh), (hl, hh), (-hl, hh - 3), (-hl - rl * 0.3, r0), (-hl - rl, r1), (-hl - rl, -r1),
           (-hl - rl * 0.3, -r0), (-hl, -hh + 3)]
    hull_local = fillet(pts, [P["rad"], P["rad"], 9, 6, 2, 2, 6, 9], 4)
    r.poly(TP(hull_local), "$housing")
    under = clip(hull_local, [(-hl - rl - 2, hh * 0.45), (hl + 2, hh * 0.45), (hl + 2, hh + 4),
                              (-hl - rl - 2, hh + 4)])
    if under:
        r.poly(TP(under), "$housing.shade", stroke="none")
    for u in (-hl + 8, -hl + 16, -hl + 24):
        r.poly(TP([(u - 2, -hh + 6), (u + 2, -hh + 6), (u + 2, hh * 0.4), (u - 2, hh * 0.4)]),
               "$housing.shade", stroke="none")
    for k in (0.45, 0.75):
        u = -hl - rl * k
        w = r0 + (r1 - r0) * k
        r.poly(TP([(u - 1.6, -w + 2), (u + 1.6, -w + 2), (u + 1.6, w * 0.5), (u - 1.6, w * 0.5)]),
               "$housing.shade", stroke="none")
    r.poly(TP(spline([(-hl + 34, -hh + 6), (hl - 10, -hh + 6), (hl - 14, -hh + 10.5), (-hl + 36, -hh + 10)],
                     per=5)), "$housing.light", stroke="none")
    part(r, "grip", J["grip"])
    part(r, "prongs", J["prongs"])
    s = P["prongs"][2]
    pl, pt, _ = P["prongs"]
    for v in (-s, s):
        blade = fillet(prong_pts(P, v), [0, 2, 2, 0], 2)
        hole = ellipse_points(hl + pl - 11, v, 3.6, 2.4, 20)
        r.poly(TP(blade), "$prong", holes=[TP(hole)])
        r.poly(TP([(hl, v + pt * 0.1), (hl + pl - 17, v + pt * 0.1), (hl + pl - 17, v + pt / 2 - 0.8),
                   (hl, v + pt / 2 - 0.8)]), "$prong.shade", stroke="none")
    part(r, "cord", J["cord"])
    r.poly(ribbon(cord_centre(P), P["cord"], P["cord"]), "$cord", smooth=True)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft grey hull with fat brass prongs", "simple": "a crisp straight-sided grey block "
        "with square brass blades and one chord shade", "professional": "a real-ratio grey housing with grip "
        "ridges, brass blades with their holes, a hard underside shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Electric plug", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    J = skeleton(r, P)
    DRAW[style](r, J, P)
    part(r, "spark", J["spark"])
    r.draw("on")
    r.poly(spark_pts(P), "$spark")
    r.draw()
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    hl = P["housing"][0]
    cm = HOUSING_CM / (2 * hl)
    meta = dict(META)
    meta["size_cm"] = {"h": round((y1 - y0) * cm, 1), "w": round((x1 - x0) * cm, 1)}
    r.asset(style=style, **meta)
    r.view("side", {})
    r.state("rest", {"spark": {"swap": "plain"}})
    r.state("spark", {"spark": {"swap": "on"}})
    r.data["description"] = (
        f"{style.capitalize()} electric plug, side view leaning about 35 degrees, the two prongs up on the right "
        f"and the cord trailing along the ground to the left: {LOOK[style]}; states rest and spark (a little "
        "yellow spark burst at the prong tips). Holdable: the drawing-less grip part is the hand point on the "
        "housing (attach to hand_r).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "electric_plug"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"electric_plug-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
