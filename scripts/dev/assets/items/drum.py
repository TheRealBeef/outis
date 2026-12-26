#!/usr/bin/env python3
"""Drum in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: a toy snare drum seen a little from above: the shell with a top and a bottom
  hoop, the zigzag tension cord between them, the drumhead as an ellipse on top) + piece_1 / piece_2 (the two
  drumsticks, tips resting on the drumhead, butts up and out in a V; pivot at each stick's butt: the built-in
  ``drum`` clip lifts and strikes them in turn) + grip (drawing-less, on the near top hoop: the hand point);
- ``PROPS``: proportions per style (shell half width, shell top height, head ellipse depth, hoop band, sticks);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view.

    python scripts/dev/assets/items/drum.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/drum.py --style simple --save

Default motion drum (items row): the sticks beat in turn. Holdable: the drawing-less ``grip`` part on the near
top hoop is the hand point (attach the drum to a person's hand_r). Rig coords: y down, ground at y 0, x 0 under
the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split, soft, thick  # noqa: E402

META = dict(id="drum", name="drum", emoji="1F941", group="objects", subgroup="musical-instrument",
            tags=["drum", "snare drum", "drumsticks", "music", "instrument", "percussion", "beat", "holdable"],
            kind="object", template="object_rigid", size_cm={"h": 40, "w": 42}, drawn="side", main="shell",
            tier=1, aliases=["snare", "drum kit", "drumstick"])

SKELETON = {"body": (None, 0, "body"), "piece_1": ("body", 2, None), "piece_2": ("body", 2, None),
            "grip": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 62, "S": 80, "E": 19, "hb": 11, "bulge": 4, "tip": 18, "bx": 66, "by": 62, "st": 10,
                "ball": 7.5, "cord": 5},
    "simple": {"W": 60, "S": 76, "E": 17, "hb": 10, "bulge": 0, "tip": 18, "bx": 66, "by": 64, "st": 9,
               "ball": 6.5, "cord": 4.5},
    "professional": {"W": 64, "S": 66, "E": 16, "hb": 8, "bulge": 0, "tip": 16, "bx": 68, "by": 70, "st": 5.5,
                     "ball": 4.2, "cord": 2.6},
}


def joints(P):
    S = P["S"]
    tip, bx, by = P["tip"], P["bx"], P["by"]
    butt = lambda s: (round(s * bx, 2), round(-S - by, 2))  # noqa: E731
    return {"body": (0.0, -S * 0.5), "piece_1": butt(-1), "piece_2": butt(1), "grip": (-P["W"] + 4.0, -S + 4.0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arc(cx, cy, rx, ry, a0, a1, n):
    """Points on an ellipse from angle a0 to a1 (degrees, y down: 0 right, 90 down, 180 left, 270 up)."""
    return [[round(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * j / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + (a1 - a0) * j / n)), 2)] for j in range(n + 1)]


def front_y(P, x, cy):
    """y of the front (lower) half of an ellipse of the shell's width centred at height cy, at x."""
    W, E = P["W"], P["E"]
    return cy + E * math.sqrt(max(0.0, 1 - (x / W) ** 2))


def band(P, cy0, cy1, n, inset=0.0):
    """The front band between two lower half ellipses (centres cy0 above, cy1 below), ``inset`` px in at the sides."""
    W, E = P["W"] - inset, P["E"]
    return arc(0, cy0, W, E, 0, 180, n) + arc(0, cy1, W, E, 180, 0, n)


def lace(P, n=8, a=68.0):
    """Zigzag tension cord across the front between the hoops (follows the shell's curve)."""
    W, S, E, hb = P["W"], P["S"], P["E"], P["hb"]
    pts = []
    for k in range(n + 1):
        x = W * math.sin(math.radians(-a + 2 * a * k / n))
        y = front_y(P, x, -S + hb) + 2 if k % 2 == 0 else front_y(P, x, -E - hb) - 2
        pts.append([round(x, 2), round(y, 2)])
    return pts


def stick_ends(P, s):
    """(tip, butt) of the stick on side s (-1 viewer's left, 1 right)."""
    S = P["S"]
    return (s * P["tip"], -S - 2.0), (s * P["bx"], -S - P["by"])


def draw_rounded(r, J, P):
    W, S, E, hb, bu = P["W"], P["S"], P["E"], P["hb"], P["bulge"]
    part(r, J, "body")
    hull = (arc(0, -S, W, E, 180, 360, 12) + [[W + bu, -S * 0.5]] + arc(0, -E, W, E, 0, 180, 12) +
            [[-W - bu, -S * 0.5]])
    r.poly(even(soft(hull, 12, count=40), 3), "$shell", smooth=True)
    sh = [[W * 0.62, front_y(P, W * 0.62, -S + hb)], [W - 4, -S + hb + 2], [W + bu - 4, -S * 0.5], [W - 5, -E - hb],
          [W * 0.6, front_y(P, W * 0.6, -E - hb)], [W * 0.72, -S * 0.5]]
    r.poly(even(soft(sh, 6, count=24), 3), "$shell.shade", smooth=True, stroke="none")
    r.poly(band(P, -S - 3, -S + hb, 14, inset=0.5), "$hoop", stroke="none")
    r.poly(band(P, -E - hb, -E - 1.5, 14, inset=2), "$hoop", stroke="none")
    r.ellipse(0, -S, W - 1, E - 1, "$hoop", stroke="none")
    r.ellipse(0, -S, W - 8, E - 5, "$head", stroke="none")
    r.poly(thick(lace(P), P["cord"], join="round"), "$cord", stroke="none")
    for i, s in ((1, -1), (2, 1)):
        tip, butt = stick_ends(P, s)
        part(r, J, f"piece_{i}")
        r.capsule(list(butt), list(tip), P["st"] / 2, fill="$stick")
        r.circle(tip[0], tip[1], P["ball"], "$stick")
    part(r, J, "grip")


def draw_simple(r, J, P):
    W, S, E, hb = P["W"], P["S"], P["E"], P["hb"]
    part(r, J, "body")
    hull = fillet(arc(0, -S, W, E, 180, 360, 4) + arc(0, -E, W, E, 0, 180, 4), 3)
    r.poly(hull, "$shell")
    lit, dark = shade_split(hull, (W * 0.15, 0), (W + 4, -S * 0.75), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$shell.shade", stroke="none")
    r.poly(band(P, -S - 3, -S + hb, 4, inset=0.5), "$hoop", stroke="none")
    r.poly(band(P, -E - hb, -E - 1.2, 4, inset=1.5), "$hoop", stroke="none")
    r.poly(arc(0, -S, W - 1, E - 1, 0, 360, 8)[:-1], "$hoop", stroke="none")
    head = arc(0, -S, W - 8, E - 4.5, 0, 360, 8)[:-1]
    r.poly(head, "$head", stroke="none")
    r.poly(thick(lace(P), P["cord"], join="mitre"), "$cord", stroke="none")
    for i, s in ((1, -1), (2, 1)):
        (tx, ty), (bx, by) = stick_ends(P, s)
        part(r, J, f"piece_{i}")
        dx, dy = tx - bx, ty - by
        d = math.hypot(dx, dy)
        nx, ny = -dy / d, dx / d
        w0, w1 = P["st"] / 2, P["st"] * 0.34
        q = [[bx + nx * w0, by + ny * w0], [tx + nx * w1, ty + ny * w1], [tx - nx * w1, ty - ny * w1],
             [bx - nx * w0, by - ny * w0]]
        r.poly(fillet(q, 2), "$stick")
        b = P["ball"]
        r.poly([[tx - b, ty - b * 0.5], [tx - b * 0.5, ty - b], [tx + b * 0.5, ty - b], [tx + b, ty - b * 0.5],
                [tx + b, ty + b * 0.5], [tx + b * 0.5, ty + b], [tx - b * 0.5, ty + b], [tx - b, ty + b * 0.5]],
               "$stick")
    part(r, J, "grip")


def draw_professional(r, J, P):
    W, S, E, hb = P["W"], P["S"], P["E"], P["hb"]
    part(r, J, "body")
    hull = even(fillet(arc(0, -S, W, E, 180, 360, 16) + arc(0, -E, W, E, 0, 180, 16), 2), 3)
    r.poly(hull, "$shell", smooth=True)
    sh = ([[W - 12, front_y(P, W - 12, -S + hb)]] + [[W - 0.8, -S + hb + 2], [W - 0.8, -E - hb]] +
          [[W - 14, front_y(P, W - 14, -E - hb)]])
    r.poly(sh, "$shell.shade", stroke="none")
    gx = -W * 0.78
    r.poly(even([[gx, front_y(P, gx, -S + hb) + 3], [gx + 6, front_y(P, gx + 6, -S + hb) + 3],
                 [gx + 5.5, front_y(P, gx + 5.5, -E - hb) - 6], [gx + 2, front_y(P, gx + 2, -E - hb) - 10]], 3),
           "$shell.light", smooth=True, stroke="none")
    r.poly(band(P, -S, -S + hb, 18), "$hoop")
    r.poly(band(P, -E - hb, -E, 18), "$hoop")
    r.ellipse(0, -S, W, E, "$hoop")
    r.ellipse(0, -S, W - 5, E - 3, "$head")
    r.poly(arc(0, -S, W - 5, E - 3, 200, 240, 6) + arc(0, -S + 2.5, W - 12, E - 6, 240, 200, 6), "$head.shade",
           stroke="none")
    r.poly(thick(lace(P, 10), P["cord"], join="round"), "$cord", stroke="none")
    for i, s in ((1, -1), (2, 1)):
        (tx, ty), (bx, by) = stick_ends(P, s)
        part(r, J, f"piece_{i}")
        dx, dy = tx - bx, ty - by
        d = math.hypot(dx, dy)
        ux, uy, nx, ny = dx / d, dy / d, -dy / d, dx / d
        w0, w1 = P["st"] / 2, P["st"] * 0.26
        nk = (tx - ux * P["ball"] * 1.2, ty - uy * P["ball"] * 1.2)
        q = [[bx + nx * w0 - ux * w0, by + ny * w0 - uy * w0], [nk[0] + nx * w1, nk[1] + ny * w1],
             [nk[0] - nx * w1, nk[1] - ny * w1], [bx - nx * w0 - ux * w0, by - ny * w0 - uy * w0]]
        r.poly(fillet(q, [2, 0, 0, 2]), "$stick")
        r.ellipse(tx - ux * 1.5, ty - uy * 1.5, P["ball"], P["ball"] * 0.72, "$stick",
                  rotate=round(math.degrees(math.atan2(dy, dx)), 1))
        r.poly([[bx + nx * w0 * 0.2 + ux * 8, by + ny * w0 * 0.2 + uy * 8],
                [bx + nx * w0 * 0.2 + ux * 40, by + ny * w0 * 0.2 + uy * 40],
                [bx + nx * w0 * 0.75 + ux * 40, by + ny * w0 * 0.75 + uy * 40],
                [bx + nx * w0 * 0.75 + ux * 8, by + ny * w0 * 0.75 + uy * 8]],
               "$stick.light" if s < 0 else "$stick.shade", stroke="none")
    part(r, J, "grip")


COLOURS = {
    "rounded": {"shell": "#e8443a", "hoop": "#ffd23f", "head": "#fff3dc", "cord": "#fff3dc", "stick": "#d99a55",
                "line": "#5a1410"},
    "simple": {"shell": "#e8443a", "hoop": "#ffd23f", "head": "#fff3dc", "cord": "#fff3dc", "stick": "#d99a55",
               "line": "#8f2a22"},
    "professional": {"shell": "#c94a3f", "hoop": "#e2b843", "head": "#f8efdc", "cord": "#f8efdc",
                     "stick": "#cf9f6e", "line": "#50201a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the drum: the shared skeleton and metadata, that style's drawing and view."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Drum", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} red toy snare drum seen a little from above: gold hoops top and bottom, a cream "
        "zigzag tension cord round the shell, a white drumhead, and two wooden drumsticks resting on the head in a "
        "V (parts piece_1 / piece_2, pivots at the butts: the default drum motion lifts them and strikes in turn, so "
        "the drum plays itself). "
        + r.wear_text() + " It also stands on the ground in front of a seated drummer.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "drum"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"drum-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
