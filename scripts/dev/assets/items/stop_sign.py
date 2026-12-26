#!/usr/bin/env python3
"""Stop sign in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the post foot on y 0: the octagonal sign plate with its STOP letters) + post
  (the metal post, behind the plate), the same in every style; no default motion (a road sign stands still: shake
  rattles it in the wind);
- ``PROPS``: proportions per style (plate width, post width, letter box, stroke);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/stop_sign.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/stop_sign.py --style simple --save

The sign: a red octagon with white STOP letters (drawn as glyph strokes, no text element), face-on on a grey post
(a road item for scenes; real size a 90 cm plate, 220 cm overall). Styles differ by shape language: rounded = one
soft octagon hull, fat round-capped letters, a soft shade band lower right, a chunky pill post; simple = a crisp
octagon with small corners, square-ended blocky letters, one straight-chord shade lower right, a straight post with
a chord-shaded right side; professional = a real road sign: thin white border, red face, clean letters, two bolt
heads, a hard shade strip + white gloss streak, a round pole with shade and light strips.

Rig coords: y down, the post foot on y 0, x 0 under the plate centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, fillet, shade_split, soft, spline, thick  # noqa: E402

META = dict(id="stop_sign", name="stop sign", emoji="1F6D1", group="travel_places", subgroup="transport-ground",
            tags=["stop sign", "stop", "road sign", "traffic sign", "octagon", "halt", "street", "road"],
            kind="prop", template="object_rigid", size_cm={"h": 220, "w": 90}, drawn="side", main="sign", tier=1)

SKELETON = {"body": (None, 0), "post": ("body", -1)}

PROPS = {
    "rounded": {"H": 196, "W": 88, "pw": 14, "lw": 0.82, "lh": 0.31, "sw": 5.6, "rad": 9},
    "simple": {"H": 196, "W": 84, "pw": 13, "lw": 0.8, "lh": 0.3, "sw": 5.0, "rad": 2.5},
    "professional": {"H": 200, "W": 82, "pw": 8, "lw": 0.72, "lh": 0.24, "sw": 4.2, "rad": 1.5, "rim": 0.055},
}


def joints(P):
    return {"body": (0.0, 0.0), "post": (0.0, 0.0), "plate": (0.0, -(P["H"] - P["W"] / 2))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    if pid == "body":
        return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def octagon(cx, cy, W):
    """Regular octagon, flat top / bottom / sides, W across the flats."""
    rc = (W / 2) / math.cos(math.radians(22.5))
    return [(round(cx + rc * math.cos(math.radians(22.5 + 45 * i)), 2),
             round(cy + rc * math.sin(math.radians(22.5 + 45 * i)), 2)) for i in range(8)]


def arc(cx, cy, rx, ry, a0, a1, n):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def chamfer(x, y, w, h, c):
    return [(x + c, y), (x + w - c, y), (x + w, y + c), (x + w, y + h - c), (x + w - c, y + h), (x + c, y + h),
            (x, y + h - c), (x, y + c)]


def glyphs(style):
    """STOP as centre-line strokes in a unit box (x 0..1, y 0..1, y down) per letter; rounded / professional
    curves, simple faceted."""
    if style == "simple":
        s = [(1.0, 0.13), (0.82, 0.0), (0.18, 0.0), (0.0, 0.14), (0.0, 0.36), (0.16, 0.5), (0.84, 0.5),
             (1.0, 0.64), (1.0, 0.86), (0.82, 1.0), (0.18, 1.0), (0.0, 0.87)]
        p_bowl = [(0.0, 0.0), (0.68, 0.0), (1.0, 0.18), (1.0, 0.38), (0.68, 0.56), (0.0, 0.56)]
    else:
        s = spline([(0.96, 0.16), (0.55, 0.0), (0.12, 0.1), (0.06, 0.3), (0.5, 0.5), (0.94, 0.7), (0.88, 0.9),
                    (0.45, 1.0), (0.04, 0.84)], per=6, closed=False)
        p_bowl = [(0.0, 0.0), (0.55, 0.0)] + arc(0.55, 0.28, 0.45, 0.28, -90, 90, 12)[1:] + [(0.0, 0.56)]
    return [
        [s],
        [[(0.0, 0.0), (1.0, 0.0)], [(0.5, 0.0), (0.5, 1.0)]],
        None,
        [[(0.0, 1.0), (0.0, 0.0)], p_bowl],
    ]


def letters(r, style, P, cx, cy, fill):
    """The STOP letters, white glyph strokes (stroke none) centred on cx, cy."""
    W, sw = P["W"], P["sw"]
    rw, rh = P["lw"] * W, P["lh"] * W
    gap = sw * 0.45
    lw = (rw - 3 * gap) / 4.1
    widths = [lw, lw * 0.96, lw * 1.18, lw * 0.96]
    x = cx - (sum(widths) + 3 * gap) / 2
    join, cap = ("mitre", "butt") if style == "simple" else ("round", "round")
    for w, strokes in zip(widths, glyphs(style)):
        x0, y0 = x + sw / 2, cy - rh / 2 + sw / 2
        ux, uy = w - sw, rh - sw
        if strokes is None:
            if style == "simple":
                out, hole = chamfer(x, cy - rh / 2, w, rh, w * 0.32), chamfer(x + sw, cy - rh / 2 + sw, w - 2 * sw,
                                                                             rh - 2 * sw, (w - 2 * sw) * 0.28)
                r.poly(out, fill, holes=[hole], stroke="none")
            else:
                r.ring(x + w / 2, cy, w / 2, w / 2 - sw, fill, ry_out=rh / 2, ry_in=rh / 2 - sw, stroke="none")
            x += w + gap
            continue
        for st in strokes:
            pts = [(round(x0 + u * ux, 2), round(y0 + v * uy, 2)) for u, v in st]
            r.poly(thick(pts, sw, join=join, cap=cap), fill, stroke="none")
        x += w + gap


def draw_rounded(r, J, P):
    cx, cy = J["plate"]
    W, pw = P["W"], P["pw"]
    part(r, J, "body")
    r.poly(soft(octagon(cx, cy, W), P["rad"], 40), "$sign", smooth=True)
    r.poly(crescent(cx, cy, W / 2 - 5, W / 2 - 5, -15, 105, 9), "$sign.shade", smooth=True, stroke="none")
    letters(r, "rounded", P, cx, cy, "$letter")
    part(r, J, "post")
    r.rrect(-pw / 2, cy, pw, -cy, pw * 0.45, "$post")


def draw_simple(r, J, P):
    cx, cy = J["plate"]
    W, pw = P["W"], P["pw"]
    face = fillet(octagon(cx, cy, W), P["rad"], 3)
    part(r, J, "body")
    r.poly(face, "$sign")
    a, b = (cx - 0.15 * W, cy + 0.62 * W), (cx + 0.62 * W, cy - 0.15 * W)
    lit, dark = shade_split(face, a, b, least=6)
    if dark:
        r.poly(dark, "$sign.shade", stroke="none")
    letters(r, "simple", P, cx, cy, "$letter")
    part(r, J, "post")
    r.rect(-pw / 2, cy, pw, -cy, "$post", r=1.5)
    r.rect(pw * 0.06, cy, pw * 0.44, -cy - 1.2, "$post.shade", stroke="none")


def draw_professional(r, J, P):
    cx, cy = J["plate"]
    W, pw = P["W"], P["pw"]
    wi = W * (1 - 2 * P["rim"])
    part(r, J, "body")
    r.poly(fillet(octagon(cx, cy, W), P["rad"], 3), "$rim")
    inner = fillet(octagon(cx, cy, wi), P["rad"], 3)
    r.poly(inner, "$sign")
    a, b = (cx - 0.1 * wi, cy + 0.56 * wi), (cx + 0.56 * wi, cy - 0.1 * wi)
    lit, dark = shade_split(inner, a, b, least=3)
    if dark:
        r.poly(dark, "$sign.shade", stroke="none")
    letters(r, "professional", P, cx, cy, "$letter")
    for dy in (-1, 1):
        r.ellipse(cx, cy + dy * wi * 0.38, 2.1, 2.1, "$bolt", stroke="none")
    r.ellipse(cx - wi * 0.27, cy - wi * 0.3, 2.6, 9, "#ffffff", rotate=50, stroke="none")
    part(r, J, "post")
    r.rect(-pw / 2, cy, pw, -cy, "$post", r=1)
    r.rect(pw * 0.12, cy, pw * 0.32, -cy - 0.8, "$post.shade", stroke="none")
    r.rect(-pw * 0.38, cy, pw * 0.32, -cy - 0.8, "$post.light", stroke="none")


COLOURS = {
    "rounded": {"sign": "#e8443a", "letter": "#fffaf2", "post": "#9aa3ad", "line": "#5a1410"},
    "simple": {"sign": "#e8443a", "letter": "#ffffff", "post": "#9aa3ad", "line": "#8c2620"},
    "professional": {"sign": "#c94a3f", "rim": "#f4f2ee", "letter": "#f8f6f2", "post": "#9b9ea3",
                     "bolt": "#c4cad1", "line": "#521d18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft red octagon with fat round white STOP letters on a chunky grey pill post",
        "simple": "a crisp red octagon with blocky white STOP letters, a straight-chord shade and a straight post",
        "professional": "a road sign: thin white border, red face, white STOP letters, bolt heads, hard shade, "
                        "gloss streak, round grey pole"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Stop sign", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.ground()
    r.data["description"] = (f"{style.capitalize()} stop sign, face-on: {LOOK[style]}. One rigid piece standing on "
                             "the ground (no default motion; shake rattles it in the wind). A road item for street "
                             "scenes, about 2.2 m tall.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "stop_sign"),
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
        sheet.save(os.path.join(a.out, f"stop_sign-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
