#!/usr/bin/env python3
""""clipboard" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the board with its paper sheet) + clip (the metal clip poking above the board's
  top edge: another material outside the silhouette, so its own part), the same in every style;
- ``PROPS``: proportions per style (board size, corner radius, paper inset, clip size);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/clipboard.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/clipboard.py --style simple --save  # check, and save when clear

Clipboard seen face on (items table: drawn front, views front), standing upright: a brown board, a white sheet
with grey text lines and tick boxes, a silver clip across the top. One rigid piece (nothing moves).
Rounded = soft toy hull, chunky pill lines, round clip with a hole; simple = cut-card board, straight-sided clip,
one straight-chord shade on the sheet; professional = real ratio, board edge shade, slim lines, clip gloss.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="clipboard", name="clipboard", emoji="1F4CB", group="objects", subgroup="office",
            tags=["clipboard", "checklist", "list", "form", "notes", "office", "survey", "inspection"],
            kind="object", template="object_rigid", size_cm={"h": 34, "w": 23, "d": 1}, drawn="front",
            main="board", tier=1, aliases=["checklist", "clip board", "list board"])

SKELETON = {"body": (None, 0), "clip": ("body", 2)}

PROPS = {
    "rounded": {"W": 116, "H": 140, "r": 20, "inset": 12, "ptop": 14, "cw": 62, "ch": 40, "rise": 18, "lw": 7},
    "simple": {"W": 110, "H": 146, "r": 7, "inset": 11, "ptop": 12, "cw": 58, "ch": 34, "rise": 15, "lw": 6},
    "professional": {"W": 108, "H": 152, "r": 6, "inset": 8, "ptop": 9, "cw": 50, "ch": 26, "rise": 11,
                     "lw": 3.6},
}


def joints(P):
    return {"body": (0.0, -P["H"] / 2), "clip": (0.0, -P["H"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def rr_pts(x, y, w, h, rt, rb, n=6):
    """Rectangle polygon, top corner radius rt, bottom corner radius rb (evenly spaced arc points)."""
    def arc(cx, cy, rad, a0, a1):
        if rad <= 0:
            return [(cx, cy)]
        return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                 cy + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    return (arc(x + rt, y + rt, rt, 180, 270) + arc(x + w - rt, y + rt, rt, 270, 360)
            + arc(x + w - rb, y + h - rb, rb, 0, 90) + arc(x + rb, y + h - rb, rb, 90, 180))


def board_box(P):
    return -P["W"] / 2, -P["H"], P["W"], P["H"]


def paper_box(P):
    x, y, w, h = board_box(P)
    i = P["inset"]
    return x + i, y + P["ptop"], w - 2 * i, h - P["ptop"] - i


def rows(P, n):
    """Text rows on the sheet: (y, x0, x1, ticked) top to bottom; a tick box at the left of each."""
    x, y, w, h = paper_box(P)
    top = -P["H"] + P["ch"] - P["rise"] + 11
    step = (y + h - 10 - top) / (n - 1)
    out = []
    for k in range(n):
        ln = (0.9, 0.7, 0.82, 0.6, 0.76)[k % 5]
        out.append((top + k * step, x + 9, x + 9 + (w - 18) * ln, k < 2))
    return out


def draw_rounded(r, J, P):
    x, y, w, h = board_box(P)
    part(r, J, "body")
    r.rrect(x, y, w, h, P["r"], "$board")
    px, py, pw, ph = paper_box(P)
    r.rrect(px, py, pw, ph, 10, "$paper", stroke="none")
    for ry, x0, x1, done in rows(P, 4):
        r.ellipse(x0 + 5, ry, 6.5, 6.5, "$tick" if done else "$text", stroke="none")
        r.capsule((x0 + 20, ry), (x1, ry), P["lw"] / 2, fill="$text", stroke="none")
    part(r, J, "clip")
    cw, ch, rise = P["cw"], P["ch"], P["rise"]
    r.rrect(-cw / 2, y - rise, cw, ch, 14, "$metal")
    r.rrect(-cw / 2 + 7, y - rise + ch - 13, cw - 14, 8, 4, "$metal.shade", stroke="none")
    r.ellipse(0, y - rise + 11, 9, 5.5, "$hole", stroke="none")


def draw_simple(r, J, P):
    x, y, w, h = board_box(P)
    part(r, J, "body")
    rad = P["r"]
    board = rr_pts(x, y, w, h, rad, rad, n=3)
    lit, dark = chord_split(board, (x + w * 0.35, y + h), (x + w, y + h * 0.55), least=6)
    r.poly(board, "$board")
    if dark:
        r.poly(dark, "$board.shade", stroke="none")
    px, py, pw, ph = paper_box(P)
    sheet = rr_pts(px, py, pw, ph, 2, 2, n=2)
    lit, dark = chord_split(sheet, (px + pw * 0.3, py + ph), (px + pw, py + ph * 0.5), least=6)
    r.poly(sheet, "$paper", stroke="none")
    if dark:
        r.poly(dark, "$paper.shade", stroke="none")
    for ry, x0, x1, done in rows(P, 5):
        r.rrect(x0, ry - 5, 10, 10, 1.5, "$tick" if done else "$text", stroke="none")
        r.rrect(x0 + 16, ry - P["lw"] / 2, x1 - x0 - 16, P["lw"], 1, "$text", stroke="none")
    part(r, J, "clip")
    cw, ch, rise = P["cw"], P["ch"], P["rise"]
    top = y - rise
    clip = [(-cw * 0.34, top), (cw * 0.34, top), (cw / 2, top + ch * 0.45), (cw / 2, top + ch),
            (-cw / 2, top + ch), (-cw / 2, top + ch * 0.45)]
    r.poly(clip, "$metal")
    r.poly([(cw / 2, top + ch * 0.45), (cw / 2, top + ch), (cw * 0.05, top + ch)], "$metal.shade", stroke="none")
    r.rrect(-9, top + 7, 18, 8, 1, "$hole", stroke="none")


def draw_professional(r, J, P):
    x, y, w, h = board_box(P)
    part(r, J, "body")
    rad = P["r"]
    r.rrect(x, y, w, h, rad, "$board")
    r.poly([(x + w - 5, y + rad), (x + w - 1, y + rad), (x + w - 1, y + h - rad), (x + w - rad, y + h - 1),
            (x + rad, y + h - 1), (x + rad, y + h - 5), (x + w - 5, y + h - 5)], "$board.shade", stroke="none")
    r.ellipse(x + 12, y + 30, 2.2, 14, "$board.light", rotate=8, stroke="none")
    px, py, pw, ph = paper_box(P)
    r.rrect(px, py, pw, ph, 1, "$paper")
    r.poly([(px + 3, py + ph - 3.5), (px + pw - 1, py + ph - 3.5), (px + pw - 1, py + ph - 1),
            (px + 3, py + ph - 1)], "$paper.shade", stroke="none")
    for ry, x0, x1, done in rows(P, 6):
        r.rrect(x0, ry - 4.5, 9, 9, 1, "$box", stroke="none")
        r.rrect(x0 + 1.6, ry - 2.9, 5.8, 5.8, 0.6, "$paper", stroke="none")
        if done:
            r.poly([(x0 + 1.5, ry - 0.5), (x0 + 3.6, ry + 2.2), (x0 + 8.6, ry - 5.2), (x0 + 6.8, ry - 6.2),
                    (x0 + 3.5, ry - 0.8), (x0 + 2.8, ry - 1.8)], "$tick", stroke="none")
        r.rrect(x0 + 15, ry - P["lw"] / 2, x1 - x0 - 15, P["lw"], 1, "$text", stroke="none")
    part(r, J, "clip")
    cw, ch, rise = P["cw"], P["ch"], P["rise"]
    top = y - rise
    r.path(f"M {-cw * 0.3} {top + 2} Q {-cw * 0.3} {top} {-cw * 0.26} {top} L {cw * 0.26} {top} "
           f"Q {cw * 0.3} {top} {cw * 0.3} {top + 2} L {cw / 2} {top + ch * 0.5} L {cw / 2} {top + ch - 2} "
           f"Q {cw / 2} {top + ch} {cw / 2 - 2} {top + ch} L {-cw / 2 + 2} {top + ch} "
           f"Q {-cw / 2} {top + ch} {-cw / 2} {top + ch - 2} L {-cw / 2} {top + ch * 0.5} Z", "$metal")
    r.poly([(-cw / 2 + 1, top + ch - 5), (cw / 2 - 1, top + ch - 5), (cw / 2 - 1, top + ch - 1),
            (-cw / 2 + 1, top + ch - 1)], "$metal.shade", stroke="none")
    r.ellipse(0, top + 7.5, 6.5, 3, "$hole", stroke="none")
    r.poly([(-cw * 0.4, top + ch * 0.58), (-cw * 0.05, top + ch * 0.58), (-cw * 0.07, top + ch * 0.58 + 2.4),
            (-cw * 0.4 + 1.5, top + ch * 0.58 + 2.4)], "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"board": "#c98a4b", "paper": "#ffffff", "metal": "#b8c4d2", "hole": "#4a4f5a", "text": "#9aa3ad",
                "tick": "#5cc46a", "line": "#4a2c12"},
    "simple": {"board": "#c98a4b", "paper": "#ffffff", "metal": "#b8c4d2", "hole": "#4a4f5a", "text": "#9aa3ad",
               "tick": "#5cc46a", "line": "#7a4f26"},
    "professional": {"board": "#975f3c", "paper": "#fbfaf6", "metal": "#c4cad1", "hole": "#4b5058",
                     "text": "#b4b8bd", "box": "#7d828a", "tick": "#4e9a58", "line": "#3c2618"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Clipboard", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    look = {"rounded": "soft rounded", "simple": "crisp cut-card", "professional": "clean"}[style]
    r.data["description"] = (f"{style.capitalize()} clipboard, front view: {look} brown board with a white sheet "
                             "of text lines and tick boxes, a silver clip across the top. One rigid piece.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "clipboard"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"clipboard-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
