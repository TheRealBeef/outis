#!/usr/bin/env python3
"""Bed in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the wooden frame = head post, foot post, side rail; the posts' feet are the
  legs) + mattress (white, between the posts, behind the frame) + pillow (against the head post) + blanket (blue,
  over the mattress, tucked behind the foot post) + mattress_top (drawing-less spot on the mattress top: attach a
  sleeper there), the same in every style;
- ``PROPS``: proportions per style (length, post heights, leg gap, rail / mattress / blanket sizes);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states made / turned_back (the blanket folded back to the foot).

    python scripts/dev/assets/items/bed.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bed.py --style simple --save

Drawn side (the catalogue view): head on the left, foot on the right. Rounded = chunky soft posts with round tops,
a puffy pillow and a soft blanket, flat colours; simple = cut-card blocks with small corners, a faceted pillow, one
straight-chord shade on each main block; professional = slim real-ratio posts with a panel line, a thin mattress
edge, hard underside shades and a white gloss streak on the head post and the pillow.
Rig coords: y down, ground at y 0, x 0 under the middle; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="bed", name="bed", emoji="1F6CF FE0F", group="objects", subgroup="household",
            tags=["bed", "sleep", "bedroom", "furniture", "household", "rest", "night"], kind="object",
            template="object_rigid", size_cm={"h": 110, "w": 205, "d": 140}, drawn="side", main="wood", tier=1,
            aliases=["bed", "double bed"])

SKELETON = {"body": (None, 0), "mattress": ("body", -4), "pillow": ("body", -3), "blanket": ("body", -2),
            "mattress_top": ("body", -1)}

PROPS = {
    "rounded": {"L": 200, "H": 112, "F": 80, "bw": 20, "lg": 26, "rh": 18, "mh": 22, "ph": 22, "pw": 50, "bt": 7,
                "fold": 0.5, "rr": 9},
    "simple": {"L": 204, "H": 106, "F": 72, "bw": 15, "lg": 22, "rh": 15, "mh": 20, "ph": 18, "pw": 46, "bt": 6,
               "fold": 0.5, "rr": 2},
    "professional": {"L": 210, "H": 108, "F": 72, "bw": 14, "lg": 20, "rh": 12, "mh": 22, "ph": 18, "pw": 44,
                     "bt": 5, "fold": 0.52, "rr": 1.5},
}


class Geo:
    """The side-view layout shared by every style."""

    def __init__(self, P):
        self.P = P
        self.x0, self.x1 = -P["L"] / 2, P["L"] / 2
        self.hi = self.x0 + P["bw"]
        self.fi = self.x1 - P["bw"]
        self.rb = -P["lg"]
        self.rt = -P["lg"] - P["rh"]
        self.mt = self.rt - P["mh"]
        self.bx = self.hi + P["pw"] * 0.78


def joints(G):
    return {"body": (0.0, 0.0), "mattress": (0.0, G.rt), "pillow": (G.hi + G.P["pw"] / 2, G.mt),
            "blanket": (0.0, G.mt), "mattress_top": (round((G.bx + G.fi) / 2 - 10, 1), G.mt)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def blanket_box(G, x_head, top_lift=0.0):
    """The blanket as one block: from x_head to behind the foot post, from its top (the mattress top lifted by its
    thickness) down the mattress side to a little behind the rail."""
    P = G.P
    return x_head, G.mt - P["bt"] - top_lift, G.fi + 4, G.rt + 3


def draw_rounded(r, J, P):
    G = Geo(P)
    bw, rr = P["bw"], P["rr"]
    part(r, J, "body")
    r.rrect(G.x0, -P["H"], bw, P["H"], bw / 2, "$wood")
    r.rrect(G.fi, -P["F"], bw, P["F"], bw / 2, "$wood")
    r.rrect(G.hi - 6, G.rt, G.fi - G.hi + 12, P["rh"], P["rh"] * 0.45, "$wood")
    part(r, J, "mattress")
    r.rrect(G.hi - 6, G.mt, G.fi - G.hi + 12, P["mh"] + 4, rr, "$sheet")
    part(r, J, "pillow")
    px = G.hi + 1
    r.ellipse(px + P["pw"] / 2, G.mt - P["ph"] / 2 + 3, P["pw"] / 2, P["ph"] / 2 + 1, "$sheet")
    part(r, J, "blanket")
    _blanket_rounded(r, G, G.bx, "plain")
    r.draw("folded")
    _blanket_rounded(r, G, G.hi + (G.fi - G.hi) * P["fold"], "folded")
    r.draw()
    part(r, J, "mattress_top")


def _blanket_rounded(r, G, xh, kind):
    P = G.P
    x0, y0, x1, y1 = blanket_box(G, xh)
    r.rrect(x0, y0, x1 - x0, y1 - y0, P["rr"] + 3, "$blanket")
    if kind != "plain":
        r.rrect(x0 - 2, y0 - 9, 34, 22, 11, "$blanket")
        r.rrect(x0 + 1, y0 + 9, 32, 9, 4.5, "$blanket.shade", stroke="none")


def chorded(r, pts, fill, a, b):
    r.poly(pts, fill)
    _lit, dark = chord_split(pts, a, b, least=6)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    G = Geo(P)
    bw = P["bw"]
    part(r, J, "body")
    head = [[G.x0, 0], [G.hi, 0], [G.hi, -P["H"] + 4], [G.hi - 3, -P["H"]], [G.x0 + 3, -P["H"]],
            [G.x0, -P["H"] + 4]]
    chorded(r, head, "$wood", (G.x0, -P["H"] * 0.25), (G.hi + 1, -P["H"] * 0.62))
    foot = [[G.fi, 0], [G.x1, 0], [G.x1, -P["F"] + 3], [G.x1 - 3, -P["F"]], [G.fi + 3, -P["F"]], [G.fi, -P["F"] + 3]]
    chorded(r, foot, "$wood", (G.fi, -P["F"] * 0.2), (G.x1 + 1, -P["F"] * 0.6))
    r.poly(rect(G.hi - 4, G.rt, G.fi + 4, G.rb), "$wood")
    part(r, J, "mattress")
    r.rrect(G.hi - 4, G.mt, G.fi - G.hi + 8, P["mh"] + 3, P["rr"], "$sheet")
    part(r, J, "pillow")
    px, pw, ph = G.hi + 1, P["pw"], P["ph"]
    top = G.mt - ph
    r.poly([[px, G.mt + 2], [px + pw, G.mt + 2], [px + pw + 3, G.mt - ph * 0.45], [px + pw - 6, top],
            [px + 6, top], [px - 1, G.mt - ph * 0.45]], "$sheet")
    pil = [[px, G.mt + 2], [px + pw, G.mt + 2], [px + pw + 3, G.mt - ph * 0.45], [px + pw - 6, top],
           [px + 6, top], [px - 1, G.mt - ph * 0.45]]
    _lit, dark = chord_split(pil, (px + pw * 0.3, G.mt + 3), (px + pw + 4, G.mt - ph * 0.6), least=6)
    if dark:
        r.poly(dark, "$sheet.shade", stroke="none")
    part(r, J, "blanket")
    _blanket_simple(r, G, G.bx, "plain")
    r.draw("folded")
    _blanket_simple(r, G, G.hi + (G.fi - G.hi) * P["fold"], "folded")
    r.draw()
    part(r, J, "mattress_top")


def _blanket_simple(r, G, xh, kind):
    P = G.P
    x0, y0, x1, y1 = blanket_box(G, xh)
    box = [[x0, y1], [x1, y1], [x1, y0], [x0 + 3, y0], [x0, y0 + 3]]
    chorded(r, box, "$blanket", (x0 + (x1 - x0) * 0.25, y1 + 1), (x1 + 1, y0 + (y1 - y0) * 0.45))
    if kind != "plain":
        roll = [[x0 - 2, y0 + 12], [x0 + 30, y0 + 12], [x0 + 32, y0 - 4], [x0 + 26, y0 - 9], [x0 + 3, y0 - 9],
                [x0 - 2, y0 - 4]]
        chorded(r, roll, "$blanket", (x0 - 2, y0 + 8), (x0 + 33, y0 - 2))


def draw_professional(r, J, P):
    G = Geo(P)
    bw = P["bw"]
    part(r, J, "body")
    rr = P["rr"]
    r.rrect(G.x0, -P["H"], bw, P["H"], rr, "$wood")
    r.rrect(G.x0 - 1.5, -P["H"] - 3, bw + 3, 4, 1.5, "$wood")
    r.rrect(G.fi, -P["F"], bw, P["F"], rr, "$wood")
    r.rrect(G.fi - 1.5, -P["F"] - 3, bw + 3, 4, 1.5, "$wood")
    r.rrect(G.hi - 3, G.rt, G.fi - G.hi + 6, P["rh"], rr, "$wood")
    r.poly(rect(G.hi, G.rb - 3.5, G.fi, G.rb), "$wood.shade", stroke="none")
    r.poly(rect(G.hi - 3.5, -P["H"] + 2, G.hi, -2), "$wood.shade", stroke="none")
    r.poly(rect(G.x1 - 3.5, -P["F"] + 2, G.x1, -2), "$wood.shade", stroke="none")
    r.poly([[G.x0 + 2, -P["H"] + 6], [G.x0 + 5, -P["H"] + 6], [G.x0 + 5, -P["H"] + 36],
            [G.x0 + 2, -P["H"] + 30]], "#ffffff", stroke="none")
    part(r, J, "mattress")
    r.rrect(G.hi - 3, G.mt, G.fi - G.hi + 6, P["mh"] + 2, 3, "$sheet")
    r.poly(rect(G.hi, G.rt - 5, G.fi, G.rt + 1), "$sheet.shade", stroke="none")
    part(r, J, "pillow")
    px, pw, ph = G.hi + 1, P["pw"], P["ph"]
    cx, cy = px + pw / 2, G.mt - ph / 2 + 2
    pts = []
    for i in range(32):
        a = 2 * math.pi * i / 32
        c, s = math.cos(a), math.sin(a)
        pts.append([round(cx + math.copysign(abs(c) ** 0.6, c) * pw / 2, 2),
                    round(cy + math.copysign(abs(s) ** 0.8, s) * ph / 2, 2)])
    r.poly(pts, "$sheet", smooth=True)
    r.poly([[px + 6, G.mt - 3], [px + pw - 6, G.mt - 3], [px + pw - 3, G.mt + 0.5], [px + 3, G.mt + 0.5]],
           "$sheet.shade", stroke="none")
    r.poly([[px + 7, cy - ph * 0.28], [px + 20, cy - ph * 0.36], [px + 21, cy - ph * 0.17], [px + 8, cy - ph * 0.1]],
           "#ffffff", smooth=True, stroke="none")
    part(r, J, "blanket")
    _blanket_professional(r, G, G.bx, "plain")
    r.draw("folded")
    _blanket_professional(r, G, G.hi + (G.fi - G.hi) * P["fold"], "folded")
    r.draw()
    part(r, J, "mattress_top")


def _blanket_professional(r, G, xh, kind):
    P = G.P
    x0, y0, x1, y1 = blanket_box(G, xh)
    r.rrect(x0, y0, x1 - x0, y1 - y0, 3, "$blanket")
    r.poly(rect(x0 + 2, y1 - 6, x1 - 2, y1 - 1), "$blanket.shade", stroke="none")
    r.poly(rect(x0 + 14, y0 + 1.5, x1 - 4, y0 + 5), "$blanket.light", stroke="none")
    if kind == "plain":
        r.rrect(x0, y0, 13, y1 - y0, 3, "$sheet")
    else:
        r.rrect(x0 - 2, y0 - 7, 30, 16, 6, "$blanket")
        r.poly(rect(x0 + 1, y0 + 4, x0 + 26, y0 + 8), "$blanket.shade", stroke="none")


COLOURS = {
    "rounded": {"blanket": "#3d8bff", "wood": "#c98a4b", "sheet": "#fff3dc", "line": "#5a3415"},
    "simple": {"blanket": "#3d8bff", "wood": "#c98a4b", "sheet": "#fff3dc", "line": "#7a4a22"},
    "professional": {"blanket": "#3a7cc4", "wood": "#975f3c", "sheet": "#f8efdc", "line": "#4a2d1a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft posts with round tops, a puffy pillow and a soft blanket, flat colours",
        "simple": "cut-card blocks with small corners, a faceted pillow and one straight-chord shade per block",
        "professional": "slim real-ratio posts, a thin mattress, hard underside shades and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Bed", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("made", {"blanket": {"swap": "plain"}})
    r.state("turned_back", {"blanket": {"swap": "folded"}})
    r.data["description"] = (f"{style.capitalize()} bed seen from the side, head on the left: {LOOK[style]}; "
                             f"states made / turned_back (blanket folded back to the foot); part mattress_top = "
                             f"where a sleeper lies (attach).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "bed"),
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
        sheet.save(os.path.join(a.out, f"bed-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
