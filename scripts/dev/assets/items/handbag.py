#!/usr/bin/env python3
"""Handbag in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the bag, wider at the base, its front face to the viewer; a dark mouth slit
  under the flap shows when it opens) + handle (the arched top handle, behind the bag, ends tucked behind the top
  edge) + grip (drawing-less, at the top of the handle: where a hand holds it) + flap (on the hinge along the top
  edge, over the front, its gold clasp on the lower edge: one piece, so the clasp folds with it);
- ``PROPS``: proportions per style (base / top half widths, bag height, flap drop, handle reach and thickness);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (closed, open).

    python scripts/dev/assets/items/handbag.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/handbag.py --style simple --save

States: ``closed`` = the flap down over the front (the rest drawing); ``open`` = the flap folded up over the top
(scale_y about the hinge: it passes edge-on and shows its lining from there). Wearable: hold it by the ``grip``
part in a hand: attach {"to": <person>, "part": "hand_r", "point": "centre", "at": [0, <bag drawn height in
scene px>]} (the bag's anchor is its base), or a scene attaches a hand to the bag's ``grip``. Default motion sway
(items row). Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, soft  # noqa: E402

META = dict(id="handbag", name="handbag", emoji="1F45C", group="objects", subgroup="clothing",
            tags=["handbag", "bag", "purse", "clutch", "fashion", "accessory", "wearable", "carry"], kind="object",
            template="object_rigid", size_cm={"h": 36, "w": 33}, drawn="side", main="bag", tier=1,
            aliases=["purse", "hand bag", "tote"])

SKELETON = {"body": (None, 0, "body"), "handle": ("body", -1, None), "grip": ("handle", -1, None),
            "flap": ("body", 2, None)}

PROPS = {
    "rounded": {"B": 64, "T": 50, "H": 82, "F": 46, "hx": 32, "hh": 48, "ht": 11, "ck": 9},
    "simple": {"B": 62, "T": 48, "H": 84, "F": 42, "hx": 30, "hh": 46, "ht": 9, "ck": 8},
    "professional": {"B": 62, "T": 47, "H": 86, "F": 40, "hx": 29, "hh": 44, "ht": 5.5, "ck": 7},
}
OPEN = 0.38


def joints(P):
    H = P["H"]
    return {"body": (0.0, -H * 0.5), "handle": (0.0, -H), "grip": (0.0, -H - P["hh"] + P["ht"] / 2),
            "flap": (0.0, -H)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def side_x(P, y):
    """The bag's right side x at height y (straight taper from the base to the top edge)."""
    return P["B"] - (P["B"] - P["T"]) * (-y) / P["H"]


def arc(cx, cy, rx, ry, a0, a1, n):
    return [[round(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * j / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + (a1 - a0) * j / n)), 2)] for j in range(n + 1)]


def bag_pts(P, bulge=0.0):
    """The bag outline: top edge, right side, base (bulging down by ``bulge`` at the middle, 0 = flat), left side.
    The base sits on y 0 at its lowest."""
    B, T, H = P["B"], P["T"], P["H"]
    base = [[B, -bulge]] + [[round(B * (1 - 2 * j / 6), 2), round(-bulge * (1 - math.sin(math.pi * j / 6)), 2)]
                            for j in range(1, 6)] + [[-B, -bulge]]
    return [[-T, -H], [T, -H]] + base


def flap_pts(P, low, n=10):
    """The flap: hinge line along the top edge (a touch wider than the bag), down the sides, then a curved lower
    edge whose middle reaches ``F`` (``low`` = share of F the sides drop to)."""
    H, F = P["H"], P["F"]
    y0 = -H
    ys = y0 + F * low
    w0 = P["T"] + 2
    w1 = side_x(P, ys) + 2
    edge = arc(0, ys, w1, F * (1 - low), 0, 180, n)
    return [[-w0, y0], [w0, y0]] + edge


def handle_pts(P, rx_extra=0.0, n=16):
    """An arch band over the top edge: outer half ellipse left -> right, the inner one back; the ends sink 8 px
    below the top edge (behind the bag)."""
    H, hx, hh, t = P["H"], P["hx"] + rx_extra, P["hh"], P["ht"]
    cy = -H
    rx_o, ry_o = hx + t / 2, hh
    rx_i, ry_i = hx - t / 2, hh - t
    out = [[-rx_o, cy + 8]] + arc(0, cy, rx_o, ry_o, 180, 360, n) + [[rx_o, cy + 8]]
    inn = [[rx_i, cy + 8]] + arc(0, cy, rx_i, ry_i, 360, 180, n) + [[-rx_i, cy + 8]]
    return out + inn


def side_band(P, y_top, x_end, w, inset, n=8):
    """A shade band hugging the right side and the base (lower right): from y_top down the side (``inset`` px in
    from the edge), round the corner and along the base to x_end; ``w`` px wide in the middle, tapering to
    nothing at both ends."""
    B, R = P["B"], 14.0
    cx, cy = side_x(P, -inset) - inset, -inset
    path = []
    for j in range(n + 1):
        y = y_top + (cy - R - y_top) * j / n
        path.append((side_x(P, y) - inset, y))
    p0, p2 = path[-1], (cx - R, cy)
    for j in range(1, 6):
        t = j / 6
        path.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * cx + t * t * p2[0],
                     (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * cy + t * t * p2[1]))
    for j in range(n + 1):
        path.append((p2[0] - (p2[0] - x_end) * j / n, cy))
    out, inn = [], []
    m = len(path) - 1
    for i, (x, y) in enumerate(path):
        k = w * max(0.0, math.sin(math.pi * i / m)) ** 0.6
        a, b = path[max(0, i - 1)], path[min(m, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d, dx / d
        out.append([round(x, 2), round(y, 2)])
        inn.append([round(x + nx * k, 2), round(y + ny * k, 2)])
    return out + inn[::-1]


def draw_rounded(r, J, P):
    H, F, B = P["H"], P["F"], P["B"]
    part(r, J, "body")
    r.poly(even(soft(bag_pts(P, bulge=0), 16), 4), "$bag", smooth=True)
    r.poly(even(side_band(P, -H + F + 6, -B * 0.1, 11, 5), 4), "$bag.shade", smooth=True, stroke="none")
    r.ellipse(0, -H + 6, P["T"] - 12, 6, "$lining", stroke="none")
    part(r, J, "handle")
    r.poly(even(handle_pts(P), 4), "$bag", smooth=True)
    for s in (-1, 1):
        r.circle(s * P["hx"], -H - 3, P["ht"] * 0.6, "$gold")
    part(r, J, "grip")
    part(r, J, "flap")
    r.poly(even(soft(flap_pts(P, 0.45, 14), 10), 4), "$flap", smooth=True)
    cy = -H + F - 4
    r.circle(0, cy, P["ck"] + 2, "$gold")
    r.draw("lining")
    r.poly(even(soft(flap_pts(P, 0.45, 14), 10), 4), "$flap.shade", smooth=True)
    r.draw()


def draw_simple(r, J, P):
    H, F, T, B = P["H"], P["F"], P["T"], P["B"]
    part(r, J, "body")
    body = fillet(bag_pts(P), [3, 3, 5, 0, 0, 0, 0, 0, 5])
    r.poly(body, "$bag")
    lit, dark = chord_split(body, (B * 0.05, 0), (B, -H * 0.62), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$bag.shade", stroke="none")
    r.poly([[-T + 8, -H + 3], [T - 8, -H + 3], [T - 12, -H + 9], [-T + 12, -H + 9]], "$lining", stroke="none")
    part(r, J, "handle")
    hx, hh, t = P["hx"], P["hh"], P["ht"]
    cy, oc = -H, 0.38
    ro, ri = hx + t / 2, hx - t / 2
    hi = hh - t
    out = [[-ro, cy + 8], [-ro, cy - hh * (1 - oc)], [-ro * (1 - oc), cy - hh], [ro * (1 - oc), cy - hh],
           [ro, cy - hh * (1 - oc)], [ro, cy + 8]]
    inn = [[ri, cy + 8], [ri, cy - hi * (1 - oc)], [ri * (1 - oc), cy - hi], [-ri * (1 - oc), cy - hi],
           [-ri, cy - hi * (1 - oc)], [-ri, cy + 8]]
    r.poly(out + inn, "$bag")
    for s in (-1, 1):
        x, e = s * hx, t * 0.62
        r.poly([[x - e, cy - 3 - e], [x + e, cy - 3 - e], [x + e, cy - 3 + e], [x - e, cy - 3 + e]], "$gold")
    part(r, J, "grip")
    part(r, J, "flap")
    w0, ys = T + 2, -H + F * 0.5
    w1 = side_x(P, ys) + 2
    flap = [[-w0, -H], [w0, -H], [w1, ys], [w1 * 0.45, -H + F], [-w1 * 0.45, -H + F], [-w1, ys]]
    r.poly(flap, "$flap")
    lit, dark = chord_split(flap, (w1 * 0.1, -H + F), (w1, -H + F * 0.2), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$flap.shade", stroke="none")
    k, cy = P["ck"], -H + F - 3
    r.poly([[-k, cy - k * 0.8], [k, cy - k * 0.8], [k, cy + k * 0.8], [-k, cy + k * 0.8]], "$gold")
    r.draw("lining")
    r.poly(flap, "$flap.shade")
    r.draw()


def draw_professional(r, J, P):
    H, F, T, B = P["H"], P["F"], P["T"], P["B"]
    part(r, J, "body")
    pts = bag_pts(P, bulge=0)
    body = even(fillet([pts[0], pts[1], [side_x(P, -H * 0.5) + 2, -H * 0.5]] + pts[2:] +
                       [[-side_x(P, -H * 0.5) - 2, -H * 0.5]], [5, 5, 0, 9, 0, 0, 0, 0, 0, 9, 0]), 4)
    r.poly(body, "$bag", smooth=True)
    r.poly(side_band(P, -H + F + 2, -B * 0.2, 10, 1.5, 10), "$bag.shade", stroke="none")
    r.poly([[-T + 6, -H + 2], [T - 6, -H + 2], [T - 9, -H + 7], [-T + 9, -H + 7]], "$lining", stroke="none")
    part(r, J, "handle")
    r.poly(even(handle_pts(P), 3), "$bag", smooth=True)
    r.poly(arc(0, -H, P["hx"] - 1, P["hh"] - 2, 200, 250, 6) + arc(0, -H, P["hx"] - 1.5, P["hh"] - 3.5, 250, 200, 6),
           "$bag.light", stroke="none")
    for s in (-1, 1):
        r.ellipse(s * P["hx"], -H - 3, 4.2, 5.2, "$gold")
    part(r, J, "grip")
    part(r, J, "flap")
    fl = even(fillet(flap_pts(P, 0.5, 14), [4, 4] + [0] * 15), 3)
    r.poly(fl, "$flap", smooth=True)
    w1 = side_x(P, -H + F * 0.5)
    r.poly(arc(0, -H + F * 0.5, w1 - 2, F * 0.5 - 2, 10, 75, 8) + arc(0, -H + F * 0.5 - 4, w1 - 10, F * 0.5 - 5,
                                                                        75, 10, 8),
           "$flap.shade", stroke="none")
    r.poly([[-T + 8, -H + 5], [-T * 0.25, -H + 5], [-T * 0.3, -H + 9], [-T + 7, -H + 10]], "$flap.light",
           smooth=True, stroke="none")
    k, cy = P["ck"], -H + F - 3
    r.rrect(-k, cy - k * 0.85, 2 * k, 1.7 * k, 2, "$gold")
    r.poly([[k - 3.5, cy - k * 0.85 + 1], [k - 0.6, cy - k * 0.85 + 1], [k - 0.6, cy + k * 0.85 - 1],
            [k - 3.5, cy + k * 0.85 - 1]], "$gold.shade", stroke="none")
    r.poly([[-k + 2, cy - k * 0.5], [-k + 6, cy - k * 0.5], [-k + 5, cy - k * 0.2], [-k + 2, cy - k * 0.2]],
           "$gold.light", stroke="none")
    r.draw("lining")
    r.poly(fl, "$flap.shade", smooth=True)
    r.draw()


COLOURS = {
    "rounded": {"bag": "#ff5fa2", "flap": "#e8337f", "gold": "#ffd23f", "lining": "#7a1f48", "line": "#5a1030"},
    "simple": {"bag": "#f2649f", "flap": "#d9447f", "gold": "#ffd23f", "lining": "#7d2a4f", "line": "#93264f"},
    "professional": {"bag": "#c25a8a", "flap": "#a8466f", "gold": "#e2b843", "lining": "#5e2742",
                     "line": "#4e1d34"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the handbag: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Handbag", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"flap": {"scale_y": 1, "swap": "plain"}})
    r.state("open", {"flap": {"scale_y": -OPEN, "swap": "lining"}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} pink top-handle handbag, front face on: a bag wider at the base, a deeper pink "
        "flap with a gold clasp, an arched handle with gold rings; states closed (flap down) and open (flap "
        "folded up over the top, lining showing, the mouth dark). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "handbag"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"handbag-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
