#!/usr/bin/env python3
""""sunglasses" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole frame with its dark lenses, one rigid piece), glint (a state-only sparkle on
  the viewer's left lens) and wear (drawing-less, on the lens line: the point that sits on a wearer's eyes);
- ``PROPS``: per style the lens half sizes, rim, bridge and temple widths and the real size;
- ``draw_<style>(r, J, P)``: that style's own construction, front (drawn) and side (profile) drawings;
- ``build(style)``: skeleton + drawing + metadata + views (front, side) + states (clear, glint).

    python scripts/dev/assets/items/sunglasses.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/sunglasses.py --style simple --save

Drawn front: a heavy brow line with flared outer corners, big dark lenses narrowing downwards. Rounded = two fat
bean rims and a fat bridge; simple = cut-card trapezoid lenses under a straight brow bar, a straight-chord shade;
professional = a real-ratio wayfarer contour with a saddle bridge, a hard lens shade and a slanted gloss streak.
The side view shows the wide temple arm running back to the ear and a sliver of the dark lens.

Rig coords: y down, the rims' bottom on y 0, x 0 under the bridge; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, even, fillet, shade_split, soft, spline, thick  # noqa: E402

META = dict(id="sunglasses", name="sunglasses", emoji="1F576 FE0F", group="objects", subgroup="clothing",
            tags=["sunglasses", "shades", "dark glasses", "sun", "cool", "summer", "beach", "eyewear", "clothing",
                  "accessory", "wearable", "face"],
            kind="object", template="object_rigid", drawn="front", main="frame", tier=2)

SKELETON = {"body": (None, 0, "body"), "glint": ("body", 3, None), "wear": ("body", 4, None)}

# a / b = half the rim's width / height, gap = between the rims, half = half the drawn width, glint = the sparkle's
# place on its lens (share of a), side_wear = the side view's shift of the wear spot
PROPS = {
    "rounded": {"a": 62, "b": 48, "gap": 26, "half": 148, "star": 17, "glint": -0.3, "side_wear": (0, 14),
                "size": {"h": 5.2, "w": 15.8, "d": 15}},
    "simple": {"a": 60, "b": 45, "gap": 28, "half": 146, "star": 16, "glint": -0.3, "side_wear": (4, 8),
                "size": {"h": 5, "w": 15.8, "d": 15}},
    "professional": {"a": 58, "b": 43, "gap": 22, "half": 136, "star": 14, "glint": 0.36, "side_wear": (20, 6),
                "size": {"h": 4.7, "w": 14.8, "d": 14.5}},
}


def centre(P):
    return P["gap"] / 2 + P["a"], -P["b"]


def joints(P):
    cx, cy = centre(P)
    return {"body": (0.0, cy), "glint": (-cx + P["a"] * P["glint"], cy - P["b"] * 0.28), "wear": (0.0, cy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def flip(pts):
    return [(-x, y) for x, y in reversed(pts)]


def star(cx, cy, R, k):
    """A 4-point sparkle."""
    return [(cx + (R if i % 2 == 0 else R * k) * math.cos(math.pi / 4 * i - math.pi / 2),
             cy + (R if i % 2 == 0 else R * k) * math.sin(math.pi / 4 * i - math.pi / 2)) for i in range(8)]


def finish(r, J, P, side_at, shape):
    """The glint's two state drawings and the wear spot."""
    part(r, J, "glint")
    r.draw("on")
    shape(*J["glint"], P["star"])
    r.draw("on@side")
    shape(*side_at, P["star"] * 0.55)
    r.draw()
    part(r, J, "wear")


def draw_rounded(r, J, P):
    a, b, half = P["a"], P["b"], P["half"]
    cx, cy = centre(P)
    H = 2 * b
    part(r, J, "body")
    # fat bean rims: an ellipse with a flared brow blob at the outer top
    rim = soft([(cx - a, -H * 0.86), (cx - a * 0.3, -H), (half, -H), (half - 2, -H * 0.66), (cx + a * 0.86, -H * 0.2),
                (cx + a * 0.3, 0), (cx - a * 0.42, 0), (cx - a * 0.92, -H * 0.28)], 24, count=60)
    r.poly(flip(rim), "$frame", smooth=True)
    r.poly(rim, "$frame", smooth=True)
    r.capsule((-cx + a * 0.7, -H * 0.72), (cx - a * 0.7, -H * 0.72), 10, fill="$frame")
    lx, ly, la, lb = cx + 1, cy + 1, a - 13, b - 12
    lens = soft([(lx - la, ly - lb * 0.9), (lx + la * 1.05, ly - lb), (lx + la * 0.8, ly + lb * 0.55),
                 (lx + la * 0.25, ly + lb), (lx - la * 0.4, ly + lb), (lx - la * 0.88, ly + lb * 0.4)], 18, count=48)
    for pts in (flip(lens), lens):
        r.poly(pts, "$lens", smooth=True, stroke="none")
    for sx in (-lx, lx):
        r.poly(crescent(sx, ly - 1, la * 0.84, lb * 0.86, 0, 90, 9), "$lens.shade", smooth=True, stroke="none")
    # profile: a fat temple pill dropping behind the ear, the rim's end with its lens
    r.draw("side")
    W = half * 0.92
    arm = [(W - 10, -H + 13), (-W * 0.35, -H + 15), (-W * 0.68, -H + 22), (-W + 12, -H * 0.42)]
    r.poly(even(fillet(thick(arm, 24, join="round"), 8), 4), "$frame", smooth=True)
    r.poly(soft([(W - 34, -H), (W, -H), (W - 2, -H * 0.4), (W - 10, 0), (W - 28, 0), (W - 36, -H * 0.5)], 12, count=40),
           "$frame", smooth=True)
    r.ellipse(W - 17, -H * 0.47, 7, H * 0.27, "$lens", stroke="none")
    r.draw()
    finish(r, J, P, (W - 17, -H * 0.56),
           lambda x, y, s: r.poly(soft(star(x, y, s, 0.32), 2.5), "#ffffff", smooth=True, stroke="none"))


def draw_simple(r, J, P):
    a, b, half = P["a"], P["b"], P["half"]
    cx, cy = centre(P)
    H = 2 * b
    part(r, J, "body")
    # one straight brow bar, trapezoid rims cut under it
    rim = fillet([(cx - a, -H * 0.94), (half, -H), (half - 3, -H * 0.7), (cx + a * 0.95, -H * 0.58),
                  (cx + a * 0.68, -H * 0.1), (cx + a * 0.5, 0), (cx - a * 0.5, 0), (cx - a * 0.76, -H * 0.12)], 3)
    r.poly(flip(rim), "$frame")
    r.poly(rim, "$frame")
    r.poly([(-cx + a - 8, -H * 0.94), (cx - a + 8, -H * 0.94), (cx - a + 12, -H * 0.66), (-cx + a - 12, -H * 0.66)],
           "$frame")
    lens = [(cx - a + 13, -H * 0.8), (cx + a * 0.84, -H * 0.83), (cx + a * 0.52, -H * 0.2), (cx + a * 0.38, -H * 0.13),
            (cx - a * 0.4, -H * 0.13), (cx - a * 0.57, -H * 0.22)]
    for pts, sx in ((flip(lens), -cx), (lens, cx)):
        pts = fillet(pts, 2)
        r.poly(pts, "$lens", stroke="none")
        _, dark = shade_split(pts, (sx - a * 0.3, 4), (sx + a * 0.85, -H), least=6)
        if dark:
            r.poly(dark, "$lens.shade", stroke="none")
    r.draw("side")
    W = half * 0.92
    r.poly(fillet([(W - 6, -H + 2), (W - 6, -H + 24), (-W * 0.5, -H + 20), (-W + 16, -H * 0.4), (-W, -H * 0.48),
                   (-W * 0.62, -H + 4)], 3), "$frame")
    r.poly(fillet([(W - 32, -H), (W, -H), (W - 8, 0), (W - 25, 0)], 3), "$frame")
    r.poly([(W - 24, -H * 0.8), (W - 9, -H * 0.8), (W - 13, -H * 0.16), (W - 20, -H * 0.16)], "$lens", stroke="none")
    r.draw()
    finish(r, J, P, (W - 16, -H * 0.6), lambda x, y, s: r.poly(star(x, y, s, 0.32), "#ffffff", stroke="none"))


def draw_professional(r, J, P):
    a, b, half = P["a"], P["b"], P["half"]
    cx, cy = centre(P)
    H = 2 * b
    part(r, J, "body")
    # the real wayfarer contour: a shallow brow rising to a pointed end piece, the lower rim a full curve
    # (one hull with the saddle bridge, so no seam shows where the rims meet it)
    rim = ([(6, -H * 0.87), (cx - a * 0.98, -H * 0.85), (cx - a * 0.72, -H * 0.94), (cx, -H * 0.98), (half - 2, -H),
            (half, -H * 0.86), (half - 7, -H * 0.7), (cx + a * 0.96, -H * 0.6)]
           + spline([(cx + a * 0.9, -H * 0.42), (cx + a * 0.7, -H * 0.14), (cx + a * 0.3, -1), (cx - a * 0.2, -1),
                     (cx - a * 0.68, -H * 0.15), (cx - a * 0.92, -H * 0.45), (cx - a, -H * 0.62), (4, -H * 0.72)],
                    per=6, closed=False))
    r.poly(fillet(rim + flip(rim), 1.5), "$frame")
    lens = fillet([(cx - a * 0.84, -H * 0.72), (cx - a * 0.7, -H * 0.83), (cx + a * 0.76, -H * 0.86),
                   (cx + a * 0.84, -H * 0.78)]
                  + spline([(cx + a * 0.77, -H * 0.44), (cx + a * 0.58, -H * 0.2), (cx + a * 0.26, -H * 0.1),
                            (cx - a * 0.18, -H * 0.1), (cx - a * 0.57, -H * 0.21), (cx - a * 0.78, -H * 0.47)],
                                   per=6, closed=False), 1.5)
    for pts, sx in ((flip(lens), -cx), (lens, cx)):
        r.poly(pts, "$lens", stroke="none")
        _, dark = shade_split(pts, (sx - a * 0.25, 2), (sx + a * 0.85, -H * 0.95), least=4)
        if dark:
            r.poly(dark, "$lens.shade", stroke="none")
        r.poly([(sx - a * 0.42, -H * 0.76), (sx - a * 0.28, -H * 0.76), (sx - a * 0.5, -H * 0.38),
                (sx - a * 0.6, -H * 0.45)], "#ffffff", stroke="none")
    for s in (-1, 1):  # the hinge rivets
        r.ellipse(s * (half - 10), -H * 0.86, 3.2, 1.8, "$metal", stroke="none")
    r.draw("side")
    W = half * 0.95
    arm = spline([(W - 8, -H + 1), (W * 0.3, -H + 2), (-W * 0.5, -H + 5), (-W * 0.78, -H * 0.8), (-W, -H * 0.4)],
           per=8, closed=False)
    low = spline([(-W + 9, -H * 0.34), (-W * 0.68, -H * 0.68), (-W * 0.45, -H + 16), (W * 0.3, -H + 18),
                  (W - 8, -H + 21)],
                         per=8, closed=False)
    r.poly(arm + low, "$frame")
    r.poly(fillet([(W - 22, -H), (W - 1, -H), (W, -H * 0.8), (W - 8, -2), (W - 13, 0), (W - 18, -2),
                   (W - 21, -H * 0.5)], 2), "$frame")
    r.poly(fillet([(W - 13, -H * 0.82), (W - 4, -H * 0.82), (W - 9, -H * 0.12), (W - 13, -H * 0.12)], 1.5), "$lens",
           stroke="none")
    r.ellipse(W - 30, -H + 10, 3.2, 1.8, "$metal", stroke="none")
    r.draw()
    finish(r, J, P, (W - 9, -H * 0.6), lambda x, y, s: r.poly(star(x, y, s, 0.24), "#ffffff", stroke="none"))


COLOURS = {
    "rounded": {"frame": "#6b7380", "lens": "#363d49", "line": "#202328"},
    "simple": {"frame": "#6b7380", "lens": "#3a414e", "line": "#2c3037"},
    "professional": {"frame": "#656c77", "lens": "#363c47", "metal": "#c4cad1", "line": "#262b33"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat soft rims with flared brow corners, a fat bridge, big dark lenses with a soft lower-right "
                   "shade",
        "simple": "cut-card trapezoid rims under one straight brow bar, dark lenses with a straight-chord shade",
        "professional": "a real-ratio wayfarer frame with a saddle bridge and hinge rivets, dark lenses with a hard "
                        "shade and a slanted gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sunglasses", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("front", {})
    dx, dy = P["side_wear"]  # the profile's own spot: the lens just ahead of the eye, the temple over it
    r.view("side", {"body": {"swap": "side"}, "wear": {"joint_x": dx, "joint_y": J["wear"][1] + dy}})
    r.state("clear", {"glint": {"swap": "plain"}})
    r.state("glint", {"glint": {"swap": "on"}})
    r.state("clear@side", {"glint": {"swap": "plain"}})
    r.state("glint@side", {"glint": {"swap": "on@side"}})
    r.wear("eye_r", "centre", fit={"rounded": 0.78}.get(style, 0.92), fit_to="head")
    # fit_to ahead of fit: attach.parse skips a hint's fit_to once fit is filled, then measures the eye, not the head
    hint = r.data["asset"]["wear"]
    r.data["asset"]["wear"] = {"fit_to": hint.pop("fit_to"), **hint}
    r.data["description"] = (
        f"{style.capitalize()} sunglasses seen from the front: {LOOK[style]}; side view = the profile (wide temple "
        "arm back to the ear, a sliver of dark lens). One rigid piece (no default motion); states clear / glint (a "
        "white sparkle on the left lens: a cool moment). " + r.wear_text() + " It also lies on a table on its own.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "sunglasses"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"sunglasses-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
