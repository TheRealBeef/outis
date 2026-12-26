#!/usr/bin/env python3
"""Placard in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, std body: the white sign board, joint at the stick's foot on y 0 so a sway rocks the
  whole sign about the foot) + stick (the wooden stick, behind the board, its top hidden by the board) + grip
  (drawing-less, low on the stick: where a hand holds it) + text (drawing-less, the board's centre: the text slot);
- ``PROPS``: proportions per style (board width / height / edge, stick width / visible length, corner radius);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view, grounded with ``r.ground(centre=False)``, then the wear
  hint (held in the right hand by the grip).

    python scripts/dev/assets/items/placard.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/placard.py --style simple --save

Drawn side (the board's face: a flat face-on thing shows that face). Default motion sway (items row): the sign
rocks about the stick's foot. Text: rig drawings hold no text, so the board keeps a drawing-less ``text`` part at
its centre (attach a text element to it). Rig coords: y down, ground at y 0, x 0 under the stick; light from the
top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="placard", name="placard", emoji="1FAA7", group="objects", subgroup="other-object",
            tags=["placard", "sign", "protest", "picket sign", "demonstration", "rally", "banner", "board",
                  "holdable"], kind="object", template="object_rigid", drawn="side", main="board", tier=1,
            aliases=["picket sign", "protest sign", "sign on a stick"])
REAL_H = 100

SKELETON = {"body": (None, 0, "body"), "stick": ("body", -1, None), "grip": ("body", 1, None),
            "text": ("body", 2, None)}

PROPS = {
    "rounded": {"W": 136, "H": 90, "e": 9, "rad": 18, "S": 78, "pw": 20, "prad": 9},
    "simple": {"W": 132, "H": 86, "e": 8, "rad": 5, "S": 86, "pw": 15, "prad": 2},
    "professional": {"W": 128, "H": 82, "e": 5, "rad": 3, "S": 96, "pw": 10, "prad": 2},
}

COLOURS = {
    "rounded": {"board": "#ffffff", "board_shade": "#d3dbe6", "wood": "#c98a4b", "line": "#3a3f48"},
    "simple": {"board": "#ffffff", "board_shade": "#d6dde7", "wood": "#c98a4b", "line": "#545a64"},
    "professional": {"board": "#f9f9f7", "board_shade": "#d9dee5", "board_light": "#ffffff", "wood": "#975f3c",
                     "line": "#4a4f58"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    yb = -P["S"]
    return {"body": (0.0, 0.0), "stick": (0.0, yb), "grip": (0.0, -P["S"] * 0.42),
            "text": (0.0, yb - P["H"] / 2 - P["e"] / 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(P):
    """Board corners: bottom at -S."""
    W, H, S = P["W"], P["H"], P["S"]
    return -W / 2, -S - H, W / 2, -S


def rect_pts(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def draw_rounded(r, J, P):
    part(r, J, "body")
    x0, y0, x1, y1 = box(P)
    hull = even(fillet(rect_pts(x0, y0, x1, y1), P["rad"], 8), 3)
    r.poly(hull, "$board", smooth=True)
    strip = clip(hull, rect_pts(x0 - 5, y1 - P["e"], x1 + 5, y1 + 5))
    if strip:
        r.poly(even(fillet(strip, 6, 6), 2.5), "$board.shade", smooth=True, stroke="none")
    part(r, J, "stick")
    pw, S = P["pw"], P["S"]
    r.capsule([0, -pw / 2], [0, -S - P["H"] * 0.4], pw / 2, fill="$wood")
    part(r, J, "grip")
    part(r, J, "text")


def draw_simple(r, J, P):
    part(r, J, "body")
    x0, y0, x1, y1 = box(P)
    hull = fillet(rect_pts(x0, y0, x1, y1), P["rad"], 3)
    r.poly(hull, "$board")
    face = fillet(rect_pts(x0, y0, x1, y1 - P["e"]), P["rad"], 3)
    _, dark = shade_split(face, (x0 + P["W"] * 0.45, y1 + 4), (x1 + 4, y0 + P["H"] * 0.3), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$board.shade", stroke="none")
    r.poly(rect_pts(x0 + P["rad"] * 0.3, y1 - P["e"], x1 - P["rad"] * 0.3, y1 - 0.5), "$board.shade",
           stroke="none")
    part(r, J, "stick")
    pw, S = P["pw"], P["S"]
    top = -S - P["H"] * 0.4
    r.poly(fillet(rect_pts(-pw / 2, top, pw / 2, 0), P["prad"], 3), "$wood")
    r.poly(rect_pts(pw / 2 - pw * 0.42, top + 2, pw / 2 - 0.8, -1.5), "$wood.shade", stroke="none")
    part(r, J, "grip")
    part(r, J, "text")


def draw_professional(r, J, P):
    part(r, J, "body")
    x0, y0, x1, y1 = box(P)
    e = P["e"]
    r.poly(fillet(rect_pts(x0, y0, x1, y1), P["rad"], 3), "$board")
    r.poly([(x1 - e, y0 + e * 0.8), (x1 - 0.8, y0 + 2.2), (x1 - 0.8, y1 - 1.2), (x0 + 2.2, y1 - 1.2),
            (x0 + e * 0.8, y1 - e), (x1 - e, y1 - e)], "$board.shade", stroke="none")
    r.poly([(x0 + 8, y0 + 6), (x0 + P["W"] * 0.42, y0 + 6), (x0 + P["W"] * 0.38, y0 + 10.5),
            (x0 + 8, y0 + 10.5)], "$board.light", stroke="none")
    part(r, J, "stick")
    pw, S = P["pw"], P["S"]
    top = -S - P["H"] * 0.4
    r.poly(fillet(rect_pts(-pw / 2, top, pw / 2, 0), P["prad"], 3), "$wood")
    r.poly(rect_pts(pw / 2 - pw * 0.36, top + 2, pw / 2 - 1, -1), "$wood.shade", stroke="none")
    r.poly(rect_pts(-pw / 2 + 1.4, -S + 6, -pw / 2 + 4.0, -S * 0.45), "$wood.light", stroke="none")
    part(r, J, "grip")
    part(r, J, "text")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft-cornered toy board with a shaded edge strip on a fat pill stick",
        "simple": "a crisp card board with small corners and one straight chord shade on a straight card stick",
        "professional": "a real-ratio foam board with a thin shaded edge, a light sheen on a slim "
                        "wooden stick with a gloss streak"}

def build(style: str) -> Rig:
    """One style of the placard: the shared skeleton and metadata, that style's drawing, view and wear hint."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Placard", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    DRAW[style](r, J, P)
    r.ground(centre=False)
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_H / (y1 - y0)
    r.asset(style=style, size_cm={"h": REAL_H, "w": round((x1 - x0) * k)}, **META)
    r.view("side", {})
    g = next(p for p in r.data["parts"] if p["id"] == "grip")["joint"]
    r.wear("hand_r", "centre", fit="held", spot=g)
    r.data["description"] = (
        f"{style.capitalize()} placard (protest / picket sign): {LOOK[style]}; a blank white board for a message "
        f"(text slot: the drawing-less text part at the board's centre, about {P['W'] - 20:g} x {P['H'] - 20:g} px "
        "of writing area: attach a text element to it). Sway (default) rocks the sign about the stick's foot. "
        + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "placard"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"placard-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
