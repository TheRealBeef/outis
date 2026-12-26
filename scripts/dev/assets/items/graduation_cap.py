#!/usr/bin/env python3
"""Graduation cap in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root: the skull cap under the mortarboard, its band's lowest point on y 0), cord (the gold
  cord across the board top from the button to an edge; drawing ``left`` = run to the other edge), prop (the
  tassel hanging off the board's near edge, pivot where it leaves the board: float / sway swing it), wear
  (drawing-less: where the wearer's crown sits inside the skull cap);
- ``PROPS``: proportions per style (board half width / half depth / thickness, skull cap widths, tassel);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/graduation_cap.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/graduation_cap.py --style simple --save

Drawn view "side" = the face the cap is known by: the square board seen from a little above (a flat diamond with
its front edges' thickness showing) on the skull cap, the tassel hanging off the near right edge. States: plain
(tassel on the right) and ``turned`` (the tassel moved to the left, as at the ceremony). Wearable: attach it to a
person's head, part ``head``, point ``top`` (the band's bottom lands on the head's top line); part ``wear`` marks
where the crown sits inside the cap. Styles differ by shape language: rounded = one soft chunky slab on a soft
skull cap, thick deep ink, flat with the board's edge and the shadow under it in the shade tone; simple = straight
diamond slab and trapezoid cap with a faceted band, one straight chord shade; professional = a thin slab at real
ratios, hard shade on the edge and the cap's far side, a light gloss streak along the board's upper-left edge.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split, soft, thick, in_px  # noqa: E402

META = dict(id="graduation_cap", name="graduation cap", emoji="1F393", group="objects", subgroup="clothing",
            tags=["graduation", "mortarboard", "cap", "hat", "school", "university", "degree", "tassel",
                  "headwear", "wearable"],
            kind="object", template="object_rigid", size_cm={"h": 17, "w": 34}, drawn="side", main="cap", tier=1)

SKELETON = {"body": (None, "body", 0), "cord": ("body", None, 2), "prop": ("body", "prop", 3),
            "wear": ("body", None, -1)}

# bw / bh = board half width / half depth (the diamond), t = board thickness (front edges), cy = board centre
# height, cw0 / cw1 = skull cap half width at the top / band, sag = the band's front sag, hx = tassel hang x
# on the near right edge, tl = tassel cord length, fl = fringe length, fw = fringe half width at the bottom
PROPS = {
    "rounded": {"bw": 100, "bh": 31, "t": 10, "cy": 74, "cw0": 50, "cw1": 52, "sag": 12, "hx": 82, "tl": 18,
                "fl": 34, "fw": 11, "kw": 6},
    "simple": {"bw": 100, "bh": 30, "t": 9, "cy": 74, "cw0": 50, "cw1": 52, "sag": 11, "hx": 82, "tl": 18,
               "fl": 34, "fw": 10, "kw": 5},
    "professional": {"bw": 100, "bh": 30, "t": 6, "cy": 72, "cw0": 50, "cw1": 53, "sag": 11, "hx": 83, "tl": 20,
                     "fl": 34, "fw": 8, "kw": 4},
}


def edge_y(P, x):
    """y of the board top's near (front) edge at x (the lower edges of the diamond)."""
    return -P["cy"] + P["bh"] * (1 - abs(x) / P["bw"])


def hang(P, side=1):
    """Where the tassel leaves the board: under the near edge's thickness at x = hx (side -1: the left edge)."""
    x = side * P["hx"]
    return x, edge_y(P, x) + P["t"]


def joints(P):
    return {"body": (0.0, -P["cy"] / 2), "cord": (0.0, -P["cy"]), "prop": hang(P), "wear": (0.0, -P["cy"] * 0.45)}


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def diamond(P, dy=0.0):
    bw, bh, cy = P["bw"], P["bh"], P["cy"]
    return [(-bw, -cy + dy), (0, -cy - bh + dy), (bw, -cy + dy), (0, -cy + bh + dy)]


def slab(P):
    """The board's whole outline: the top diamond plus its two front edges' thickness."""
    bw, bh, cy, t = P["bw"], P["bh"], P["cy"], P["t"]
    return [(-bw, -cy), (0, -cy - bh), (bw, -cy), (bw, -cy + t), (0, -cy + bh + t), (-bw, -cy + t)]


def edge_band(P):
    """The front edges' face (below the top diamond's lower edges)."""
    bw, bh, cy, t = P["bw"], P["bh"], P["cy"], P["t"]
    return [(-bw, -cy), (0, -cy + bh), (bw, -cy), (bw, -cy + t), (0, -cy + bh + t), (-bw, -cy + t)]


def skull(P, n=12):
    """The skull cap: sides from under the board down to the band, the band's bottom sagging forward to y 0."""
    w0, w1, sag, cy = P["cw0"], P["cw1"], P["sag"], P["cy"]
    top = -cy + 4
    pts = [(-w0, top), (w0, top), (w1, -sag)]
    for i in range(1, n):
        u = i / n
        x = w1 - 2 * w1 * u
        pts.append((x, -sag * (1 - (1 - (2 * u - 1) ** 2))))
    pts.append((-w1, -sag))
    return pts


def tassel_pts(P, side=1):
    """The fringe: a flared skirt from the knot down, the bottom a little rounded."""
    hx, hy = hang(P, side)
    k = hy + P["tl"]
    kw, fw, fl = P["kw"], P["fw"], P["fl"]
    return [(hx - kw, k), (hx + kw, k), (hx + fw, k + fl), (hx + fw * 0.4, k + fl + 3), (hx - fw * 0.4, k + fl + 3),
            (hx - fw, k + fl)]


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(fillet(skull(P), 10), 3), "$cap", smooth=True)
    cy = P["cy"]
    r.poly(even(fillet([(-P["cw0"] + 3, -cy + 4), (P["cw0"] - 3, -cy + 4), (P["cw0"] - 2, -cy + 22),
                        (0, -cy + 30), (-P["cw0"] + 2, -cy + 22)], 6), 3), "$cap.shade", smooth=True, stroke="none")
    r.poly(even(fillet(slab(P), 9), 3), "$cap", smooth=True)
    r.poly(even(fillet(edge_band(P), 5), 3), "$cap.shade", smooth=True, stroke="none")
    r.ellipse(0, -cy, 9, 5, "$cap.shade", stroke="none")
    r.ellipse(0, -cy - 1, 5, 3, "$tassel", stroke="none")
    part(r, J, "cord")
    _cord(r, P, 1, 6)
    r.draw("left")
    _cord(r, P, -1, 6)
    r.draw()
    part(r, J, "prop")
    hx, hy = hang(P)
    r.capsule((hx, hy - 4), (hx, hy + P["tl"] + 2), 3.5, fill="$tassel")
    r.poly(even(fillet(tassel_pts(P), 5), 2.5), "$tassel", smooth=True)
    part(r, J, "wear")


def _cord(r, P, side, w):
    """The cord across the board top: button -> the near edge above the hang point, stroke none."""
    hx, hy = hang(P, side)
    ey = hy - P["t"]
    r.poly(thick([(0, -P["cy"]), (hx * 0.55, -P["cy"] + 4), (hx - side * 3, ey - 3)], w), "$tassel",
           stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body")
    cap = skull(P, n=6)
    r.poly(fillet(cap, 3), "$cap")
    cy = P["cy"]
    _, dark = shade_split(cap, (8, 2), (P["cw1"] + 6, -cy + 6), least=6)
    if dark:
        r.poly(dark, "$cap.shade", stroke="none")
    r.poly([(-P["cw0"] + 2, -cy + 4), (P["cw0"] - 2, -cy + 4), (P["cw0"] - 1, -cy + 18), (0, -cy + 26),
            (-P["cw0"] + 1, -cy + 18)], "$cap.shade", stroke="none")
    r.poly(fillet(slab(P), 3), "$cap")
    r.poly(edge_band(P), "$cap.shade", stroke="none")
    top = diamond(P)
    _, dark = shade_split(top, (20, -cy - P["bh"] - 4), (P["bw"] - 30, -cy + P["bh"]), least=6)
    if dark:
        r.poly(dark, "$cap.shade", stroke="none")
    r.poly([(-8, -cy), (0, -cy - 5), (8, -cy), (0, -cy + 5)], "$cap.shade", stroke="none")
    part(r, J, "cord")
    _cord_simple(r, P, 1)
    r.draw("left")
    _cord_simple(r, P, -1)
    r.draw()
    part(r, J, "prop")
    hx, hy = hang(P)
    r.rect(hx - 2.5, hy - 4, 5, P["tl"] + 6, "$tassel")
    fr = tassel_pts(P)
    r.poly(fillet(fr, 2), "$tassel")
    _, dark = shade_split(fr, (hx + 1, fr[0][1] - 2), (hx + 4, fr[2][1] + 6), least=4)
    if dark:
        r.poly(dark, "$tassel.shade", stroke="none")
    part(r, J, "wear")


def _cord_simple(r, P, side):
    hx, hy = hang(P, side)
    ey = hy - P["t"]
    r.poly(thick([(0, -P["cy"]), (hx - side * 3, ey - 3)], 5, join="mitre", cap="butt"), "$tassel", stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body")
    cap = skull(P, n=16)
    r.poly(fillet(cap, 4), "$cap")
    cy = P["cy"]
    r.poly([(P["cw0"] * 0.45, -cy + 4), (P["cw0"] - 1, -cy + 4), (P["cw1"] - 1.5, -P["sag"] - 1),
            (P["cw1"] * 0.5, -P["sag"] * 0.3), (P["cw1"] * 0.45, -P["sag"] * 0.3 - 2)], "$cap.shade", stroke="none")
    r.poly([(-P["cw0"] + 1.5, -cy + 4), (P["cw0"] - 1.5, -cy + 4), (P["cw0"] - 1, -cy + 15), (0, -cy + 22),
            (-P["cw0"] + 1, -cy + 15)], "$cap.shade", stroke="none")
    r.poly(fillet(slab(P), 2), "$cap")
    r.poly(edge_band(P), "$cap.shade", stroke="none")
    bw, bh = P["bw"], P["bh"]
    a, b = (-bw + 22, -cy - 4), (-30, -cy - bh + 12)
    r.poly([(a[0], a[1]), (b[0], b[1]), (b[0] + 4, b[1] + 3), (a[0] + 6, a[1] + 1)], "$cap.light", stroke="none")
    r.ellipse(0, -cy, 7, 3.5, "$cap.shade", stroke="none")
    part(r, J, "cord")
    _cord(r, P, 1, 3.5)
    r.draw("left")
    _cord(r, P, -1, 3.5)
    r.draw()
    part(r, J, "prop")
    hx, hy = hang(P)
    r.capsule((hx, hy - 3), (hx, hy + P["tl"] + 2), 2.2, fill="$tassel")
    fr = tassel_pts(P)
    r.poly(fillet(fr, 2), "$tassel")
    k = fr[0][1]
    r.rect(hx - P["kw"] + 0.5, k + 0.5, 2 * P["kw"] - 1, 3.5, "$tassel.shade", stroke="none")
    for dx in (-0.45, 0.15, 0.6):
        x0 = hx + dx * P["kw"]
        r.poly([(x0 - 1.4, k + 5), (x0 + 1.4, k + 5), (hx + dx * P["fw"] * 0.9 + 1.5, k + P["fl"] - 1),
                (hx + dx * P["fw"] * 0.9 - 1.5, k + P["fl"] - 1)], "$tassel.shade", stroke="none")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"cap": "#4a4f5a", "tassel": "#f0b040", "line": "#1f2228"},
    "simple": {"cap": "#4a4f5a", "tassel": "#ffd23f", "line": "#2b2e33"},
    "professional": {"cap": "#40454e", "tassel": "#e2b843", "line": "#1b1d21"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft chunky mortarboard on a soft skull cap, flat with the edge shaded",
        "simple": "a straight diamond mortarboard on a trapezoid cap with a faceted band, one chord shade",
        "professional": "a thin mortarboard at real ratios, shaded edge and far side, a gloss streak on the board"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Graduation cap", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    dx = 2 * P["hx"]
    r.state("plain", {"prop": {"x": 0}, "cord": {"swap": "plain"}})
    r.state("turned", {"prop": {"x": in_px(-dx)}, "cord": {"swap": "left"}})
    r.ground()
    _b = __import__("outis_anim").bounds(r.shapes())
    r.wear("head", "top", fit=1.3, spot=(0.0, -0.37 * (_b[3] - _b[1])))
    r.data["description"] = (f"{style.capitalize()} graduation cap: {LOOK[style]}; a gold tassel hangs off the near "
                             "edge (part prop: float / sway swing it). States: plain (tassel on the right), turned "
                             "(tassel moved to the left, as at the ceremony). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "graduation_cap"),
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
        sheet.save(os.path.join(a.out, f"graduation_cap-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
