#!/usr/bin/env python3
""""puzzle piece" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the card piece, one rigid part) + grip (drawing-less hand point at the centre), the
  same in every style;
- ``PROPS``: per style the square body side, knob neck / head sizes, corner radius and card-edge depth;
- ``outline(P, sock)``: the shared tab / socket layout (tabs top and right, sockets left and bottom) as points per
  style's own knob construction (rounded fat round knobs, simple faceted heads on straight necks, professional
  real-ratio spline knobs);
- ``draw_<style>(r, P)``: that style's own body + shading;
- ``build(style)``: skeleton + drawing + ground + metadata + colour variants (green / blue / red / yellow) + wear.

    python scripts/dev/assets/items/puzzle_piece.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/puzzle_piece.py --style simple --save

A single jigsaw piece seen face-on, standing on its bottom edge: a square card with a round tab on the top and
right edges and matching round sockets on the left and bottom. Rounded = a chunky soft toy tile with a thick card
edge showing lower right, flat face; simple = a crisp cut-card piece with faceted knob heads and one straight
chord shade lower right; professional = real-ratio piece, a thin card edge in the shade tone and a gloss streak
top left. Default motion float (items row); holdable (grip).

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="puzzle_piece", name="puzzle piece", emoji="1F9E9", group="activities", subgroup="game",
            tags=["puzzle piece", "puzzle", "jigsaw", "jigsaw piece", "piece", "game", "fit", "solution",
                  "teamwork", "missing piece"],
            kind="object", template="object_rigid", drawn="side", main="card", tier=1,
            aliases=["jigsaw piece", "jigsaw"])

SKELETON = {"body": (None, 0, "body"), "grip": ("body", 1, None)}

REAL_S = 2.2

PROPS = {
    "rounded": {"S": 124, "nw": 0.115, "hr": 0.165, "hc": 0.19, "rad": 18, "flare": 6, "depth": (6, 8),
                "facets": 16},
    "simple": {"S": 128, "nw": 0.09, "hr": 0.145, "hc": 0.185, "rad": 3, "flare": 2, "depth": None,
               "facets": 7},
    "professional": {"S": 132, "nw": 0.078, "hr": 0.132, "hc": 0.172, "rad": 4, "flare": 3, "depth": (3, 4.5),
                     "facets": 20},
}
TABS = ("tab", "tab", "sock", "sock")


def part(r, pid, at=(0, 0)):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def outline(P):
    """Closed outline (points, per-point fillet radius) clockwise from the top-left corner; body centred on
    (0, 0). Each edge: corner, neck root, knob head (outward for a tab, inward for a socket), neck root."""
    S = P["S"]
    h = S / 2
    corners = [(-h, -h), (h, -h), (h, h), (-h, h)]
    phi0 = math.asin(P["nw"] / P["hr"])
    n = P["facets"]
    pts, rads = [], []
    for i, kind in enumerate(TABS):
        p0, p1 = corners[i], corners[(i + 1) % 4]
        dx, dy = (p1[0] - p0[0]) / S, (p1[1] - p0[1]) / S
        nx, ny = dy, -dx
        sgn = 1 if kind == "tab" else -1

        def at(s, o):
            return (p0[0] + dx * s * S + nx * o * S * sgn, p0[1] + dy * s * S + ny * o * S * sgn)
        pts.append(p0)
        rads.append(P["rad"])
        pts.append(at(0.5 - P["nw"], 0))
        rads.append(P["flare"])
        for k in range(n + 1):
            f = phi0 + (2 * math.pi - 2 * phi0) * k / n
            pts.append(at(0.5 - P["hr"] * math.sin(f), P["hc"] - P["hr"] * math.cos(f)))
            rads.append(0)
        pts.append(at(0.5 + P["nw"], 0))
        rads.append(P["flare"])
    return pts, rads


def _shift(pts, d):
    return [(round(x + d[0], 2), round(y + d[1], 2)) for x, y in pts]


def draw_rounded(r, P):
    pts, rads = outline(P)
    face = even(fillet(pts, rads, 6), 3)
    part(r, "body")
    r.poly(_shift(face, P["depth"]), "$card.shade", smooth=True)
    r.poly(face, "$card", smooth=True)
    part(r, "grip")


def draw_simple(r, P):
    pts, rads = outline(P)
    face = fillet(pts, rads, 2)
    S = P["S"]
    part(r, "body")
    r.poly(face, "$card")
    _, dark = shade_split(face, (-S * 0.2, S * 0.62), (S * 0.62, -S * 0.12), least=6)
    for pc in split_pieces(dark):
        r.poly(pc, "$card.shade", stroke="none")
    part(r, "grip")


def draw_professional(r, P):
    pts, rads = outline(P)
    face = even(fillet(pts, rads, 5), 2)
    S = P["S"]
    h = S / 2
    part(r, "body")
    r.poly(_shift(face, P["depth"]), "$card.shade", smooth=True)
    r.poly(face, "$card", smooth=True)
    r.ellipse(-h + 19, -h + 15, 12, 3.4, "$card.light", rotate=-38, stroke="none")
    part(r, "grip")


COLOURS = {
    "rounded": {"card": "#5cc46a", "line": "#1f4a24"},
    "simple": {"card": "#5cc46a", "line": "#35763f"},
    "professional": {"card": "#4e9a58", "line": "#1f3e23"},
}
CARD = {
    "green": {s: (c["card"], c["line"]) for s, c in COLOURS.items()},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#1f4f99"),
             "professional": ("#3a7cc4", "#1d3e62")},
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#8c2a22"),
            "professional": ("#c94a3f", "#5a211c")},
    "yellow": {"rounded": ("#ffd23f", "#5a4210"), "simple": ("#ffd23f", "#8f6d14"),
               "professional": ("#e2b843", "#5c4a1b")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft toy tile with fat round knobs and a thick card edge showing lower right",
        "simple": "a crisp cut-card piece with faceted knob heads and a straight-chord shade lower right",
        "professional": "a real-ratio piece with a thin card edge lower right and a gloss streak top left"}


def _make(style):
    r = Rig("Puzzle piece", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, PROPS[style])
    r.ground()
    return r


def _size():
    """size_cm from the middle style (simple): body side REAL_S, drawn box with the tabs."""
    x0, y0, x1, y1 = bounds(_make("simple").shapes())
    k = REAL_S / PROPS["simple"]["S"]
    return {"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 0.2}


def build(style: str) -> Rig:
    r = _make(style)
    r.asset(style=style, size_cm=_size(), **META)
    r.view("side", {})
    for name, cols in CARD.items():
        fill, ink = cols[style]
        r.variant("colour", name, colours={"card": fill, "line": ink})
    body = next(p for p in r.data["parts"] if p["id"] == "body")
    x0, y0, x1, y1 = bounds(body["shapes"])
    S = PROPS[style]["S"]
    r.wear("hand_r", "centre", fit="held", spot=(x0 + S / 2, y1 - S / 2))
    r.data["description"] = (f"{style.capitalize()} jigsaw puzzle piece seen face-on, standing on its bottom edge: "
                             f"{LOOK[style]}; round tabs on the top and right edges, matching sockets on the left "
                             f"and bottom; colours green / blue / red / yellow (param colour). Default motion "
                             f"float. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "puzzle_piece"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"puzzle_piece-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
