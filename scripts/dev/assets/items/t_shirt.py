#!/usr/bin/env python3
"""t-shirt in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole shirt laid flat, face-on: hem on y 0), the same in every style; one rigid
  piece (float / shake / sway move the whole drawing);
- ``PROPS``: proportions per style (collar, shoulder, sleeve, side and hem points; trim widths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants.

    python scripts/dev/assets/items/t_shirt.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/t_shirt.py --style simple --save

The shirt: a crew-neck tee seen from the front, short sleeves angled out and down, a ringer trim (collar band and
sleeve cuffs in cream) and the inside back of the neck in the shade tone. Styles differ by shape language:
rounded = one soft chunky hull with big round corners, bright red, thick deep ink, flat; simple = a straight-sided
cut-card hull with small corners and one straight chord shading the lower right; professional = real-ratio contour
(shoulder slope, a little waist), a hard shade strip down the right side and under the right sleeve, thin fold
creases and a light streak on the left shoulder.
Wearable: show it worn by attaching it to a person's chest ({"attach": {"to": <id>, "part": "spine", "point":
"centre", "at": [0, <half the drawn height>]}}, scaled to the torso), or held up by the shoulders in a hand
(part "hand_r"). Colour variants blue, yellow, green, grey (the trim stays cream).

Rig coords: y down, the hem on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, fillet, ribbon, soft  # noqa: E402

META = dict(id="t_shirt", name="t-shirt", emoji="1F455", group="objects", subgroup="clothing",
            tags=["t-shirt", "tshirt", "tee", "shirt", "top", "clothing", "clothes", "laundry", "wearable"],
            kind="object", template="object_rigid", size_cm={"h": 72, "w": 86, "d": 1}, drawn="front",
            main="shirt", tier=1)

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"nw": 19, "T": -138, "d": 16, "bw": 7, "S": (50, -130), "so": (86, -104), "si": (68, -76),
                "ua": (44, -92), "waist": None, "hem": (46, 0), "cw": 10, "rad": 13},
    "simple": {"nw": 17, "T": -140, "d": 14, "bw": 6, "S": (48, -132), "so": (84, -110), "si": (70, -84),
               "ua": (44, -98), "waist": None, "hem": (44, 0), "cw": 8, "rad": 3},
    "professional": {"nw": 16, "T": -140, "d": 14, "bw": 4.5, "S": (46, -133), "so": (82, -108), "si": (68, -86),
                     "ua": (43, -98), "waist": (40, -52), "hem": (43, 0), "cw": 6, "rad": 2.5},
}


def joints(P):
    return {"body": (0.0, -60.0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def _mirror(pts):
    return [(-x, y) for x, y in pts]


def right_half(P):
    """Neck corner -> shoulder -> sleeve -> side -> hem corner (x > 0)."""
    side = [P["ua"]] + ([P["waist"]] if P["waist"] else []) + [P["hem"]]
    return [(P["nw"], P["T"]), P["S"], P["so"], P["si"]] + side


def hull_pts(P):
    """The whole outline, clockwise from the left neck corner (back neck line across the top)."""
    rh = right_half(P)
    return rh + _mirror(rh)[::-1]


def shoulder_y(P, x):
    """y on the shoulder line at x (between the neck corner and the shoulder seam end)."""
    (x0, y0), (x1, y1) = (P["nw"], P["T"]), P["S"]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def scoop(P, hw, depth, n=13, cap=None):
    """The front neck curve from (-hw, top) down to (0, T + depth) and up to (hw, top), left to right."""
    out = []
    for i in range(n):
        t = -1 + 2 * i / (n - 1)
        x = hw * t
        top = cap(abs(x)) if cap else P["T"]
        y = P["T"] + depth * math.cos(t * math.pi / 2) ** 0.8
        out.append((x, max(y, top) if cap else y))
    return out


def neck_inside(P):
    """The inside back of the neck: the back neck line over the front scoop (shade tone)."""
    return scoop(P, P["nw"], P["d"])[::-1]


def collar_band(P):
    """The ribbed collar band: a strip below the scoop, its ends on the shoulder line."""
    nw, bw = P["nw"], P["bw"]
    inner = scoop(P, nw, P["d"])
    ow = nw + bw * 0.9
    outer = []
    for i in range(13):
        t = -1 + 2 * i / 12
        x = ow * t
        y = P["T"] + (P["d"] + bw) * math.cos(t * math.pi / 2) ** 0.8
        outer.append((x, max(y, shoulder_y(P, abs(x))) if abs(x) > nw else y))
    return inner + outer[::-1]


def cuff_window(P, sign=1, out=40.0, along=14.0):
    """A convex window over the sleeve end, cw deep into the sleeve (sign -1 = the left sleeve)."""
    (ax, ay), (bx, by) = P["so"], P["si"]
    dx, dy = bx - ax, by - ay
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    nx, ny = uy, -ux
    if nx * (ax - P["ua"][0]) + ny * (ay - P["ua"][1]) < 0:
        nx, ny = -nx, -ny
    cw = P["cw"]
    a0 = (ax - ux * along - nx * cw, ay - uy * along - ny * cw)
    b0 = (bx + ux * 1.5 - nx * cw, by + uy * 1.5 - ny * cw)
    a1 = (ax - ux * along + nx * out, ay - uy * along + ny * out)
    b1 = (bx + ux * 1.5 + nx * out, by + uy * 1.5 + ny * out)
    w = [a0, b0, b1, a1]
    return [(x * sign, y) for x, y in w] if sign < 0 else w


def trims(r, P, hull, colour="$trim"):
    """Collar band + both cuffs (stroke none, on the hull)."""
    r.poly(collar_band(P), colour, stroke="none")
    for sign in (1, -1):
        c = clip(hull, cuff_window(P, sign))
        if c:
            r.poly(c, colour, stroke="none")


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    pts = hull_pts(P)
    rad = [3 if abs(x) == P["nw"] and y == P["T"] else P["rad"] for x, y in pts]
    hull = soft(pts, rad, count=64)
    body.poly(hull, "$shirt", smooth=True)
    r.poly(neck_inside(P), "$shirt.shade", stroke="none", smooth=True)
    trims(r, P, hull)


def draw_simple(r, J, P):
    body = part(r, J, "body")
    pts = hull_pts(P)
    rad = [0 if abs(x) == P["nw"] and y == P["T"] else P["rad"] for x, y in pts]
    hull = fillet(pts, rad, 3)
    body.poly(hull, "$shirt")
    r.poly(neck_inside(P), "$shirt.shade", stroke="none")
    a, b = (-12.0, 10.0), (92.0, -112.0)
    xr = P["ua"][0] + 16
    torso = [p for p in hull if p[1] >= P["ua"][1] + 2 and abs(p[0]) <= P["hem"][0] + 0.5]
    dark = clip(torso, [a, (xr, 10.0), (xr, a[1] + (b[1] - a[1]) * (xr - a[0]) / (b[0] - a[0]))])
    if dark:
        r.poly(dark, "$shirt.shade", stroke="none")
    trims(r, P, hull)


def draw_professional(r, J, P):
    body = part(r, J, "body")
    pts = hull_pts(P)
    rad = [0 if abs(x) == P["nw"] and y == P["T"] else P["rad"] for x, y in pts]
    hull = fillet(pts, rad, 3)
    body.poly(hull, "$shirt")
    r.poly(neck_inside(P), "$shirt.shade", stroke="none")
    ux0, uy0 = P["ua"]
    side = clip(hull, [(33, 2), (36, uy0 + 12), (ux0 + 3, uy0 - 2), (70, uy0 - 2), (70, 2)])
    if side:
        r.poly(side, "$shirt.shade", stroke="none")
    (ux, uy), (sx, sy) = P["ua"], P["si"]
    dx, dy = sx - ux, sy - uy
    L = math.hypot(dx, dy)
    nx, ny = dy / L, -dx / L
    if ny > 0:
        nx, ny = -nx, -ny
    w = 7
    win = [(ux, uy + 4), (sx + dx * 0.4, sy + dy * 0.4 + 4),
           (sx + dx * 0.4 + nx * w, sy + dy * 0.4 + ny * w), (ux + nx * w, uy + ny * w)]
    under = clip(hull, win)
    if under:
        r.poly(under, "$shirt.shade", stroke="none")
    r.poly(ribbon([(-38, -90), (-30, -78), (-24, -66)], 3.2, 0.6, tip=3), "$shirt.shade", stroke="none")
    r.poly(ribbon([(24, -42), (14, -28), (8, -16)], 2.8, 0.6, tip=3), "$shirt.shade", stroke="none")
    r.poly([(-41, -7.5), (31, -7.5), (31, -5.5), (-41, -5.5)], "$shirt.shade", stroke="none")
    r.poly(ribbon([(-44, -122), (-36, -126), (-27, -127)], 4.2, 1.2, tip=4), "$shirt.light", smooth=True,
           stroke="none")
    trims(r, P, hull)


COLOURS = {
    "rounded": {"shirt": "#e8443a", "trim": "#fff3dc", "line": "#5a1410"},
    "simple": {"shirt": "#e8443a", "trim": "#fff3dc", "line": "#8c2620"},
    "professional": {"shirt": "#c94a3f", "trim": "#f8efdc", "line": "#521d18"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#1f5299"),
             "professional": ("#3a7cc4", "#18324f")},
    "yellow": {"rounded": ("#ffd23f", "#5a4410"), "simple": ("#ffd23f", "#8f6d12"),
               "professional": ("#e2b843", "#5c4714")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3a"),
              "professional": ("#4e9a58", "#1f3f24")},
    "grey": {"rounded": ("#9aa3ad", "#2f353d"), "simple": ("#9aa3ad", "#545c66"),
             "professional": ("#9b9ea3", "#3c3f44")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft chunky hull, flat bright red",
        "simple": "a straight-sided cut-card hull with a straight-chord shade",
        "professional": "a real-ratio contour with a shade strip, fold creases and a light streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("T-shirt", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    for name, cols in VARIANTS.items():
        shirt, line = cols[style]
        r.variant("colour", name, colours={"shirt": shirt, "line": line})
    _b = __import__("outis_anim").bounds(r.shapes())
    r.wear("spine", "top", fit=1.6 if style == "rounded" else 1.25, spot=(0.0, -0.94 * (_b[3] - _b[1])))
    r.data["description"] = (
        f"{style.capitalize()} crew-neck t-shirt from the front, cream ringer collar and cuffs: {LOOK[style]}. One "
        "piece (float / shake / sway move it). " + r.wear_text() + " Colour variants blue, yellow, green, grey.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "t_shirt"),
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
        sheet.save(os.path.join(a.out, f"t_shirt-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
