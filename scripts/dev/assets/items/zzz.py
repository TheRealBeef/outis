#!/usr/bin/env python3
"""zzz (sleep letters) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root pivot, drawing-less) + piece_1-3 (the three Z letters rising up to the right and
  growing, each pivoting at its own centre; the lowest point on y 0), the same in every style; its default motion
  ``ripple`` (items row) bobs the letters one after another, ``float`` / ``pulse`` move the whole mark;
- ``PROPS``: proportions per style (letter sizes, stroke, slant, spacing);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/zzz.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/zzz.py --style simple --save

The mark: three Z glyphs, small at the lower left, larger up to the right (sleep rising off a head). Styles differ
by shape language: rounded = fat soft letters with round corners, bright blue, thick deep ink, flat; simple =
crisp straight-cut letters with one straight chord shading the lower right of each; professional = slim slanted
letters, the underside of each bar in the shade tone, a white gloss streak on the big letter's top bar.
No face. An effect next to a character: attach it to the head ({"attach": {"to": <id>, "part": "head", "point":
"top", "at": [dx, dy]}}, offset up and to the facing side); it casts no ground shadow (items row). Nominal size
h 20 cm: scale it in the scene.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, soft  # noqa: E402

META = dict(id="zzz", name="ZZZ", emoji="1F4A4", group="smileys_emotion", subgroup="emotion",
            tags=["zzz", "sleep", "sleeping", "snore", "tired", "comic", "effect", "emotion", "symbol"], kind="prop",
            template="object_rigid", size_cm={"h": 20, "w": 27}, drawn="side", main="letter", tier=1)

SKELETON = {"body": (None, 0), "piece_1": ("body", 1), "piece_2": ("body", 1), "piece_3": ("body", 1)}

PROPS = {
    "rounded": {"H": (40, 56, 78), "wr": 0.92, "t": 0.30, "sl": 0.0, "gap": 22, "lift": (0, 30, 62)},
    "simple": {"H": (38, 54, 76), "wr": 0.90, "t": 0.26, "sl": 0.0, "gap": 17, "lift": (0, 30, 62),
               "cut": 0.35},
    "professional": {"H": (36, 52, 74), "wr": 0.86, "t": 0.19, "sl": 0.16, "gap": 19, "lift": (0, 30, 62)},
}


def at(P):
    """Each letter's lower-left corner (x, y up), left to right with ``gap`` clear between them."""
    out, x = [], 0.0
    for i, H in enumerate(P["H"]):
        out.append((x, P["lift"][i]))
        x += H * P["wr"] + P["gap"]
    return out


def letter(P, i):
    """Z outline (closed, y down): top bar, diagonal, bottom bar; lower-left corner at P['at'][i]."""
    H = P["H"][i]
    W = H * P["wr"]
    t = H * P["t"]
    a = t * 1.25
    x0, yb = at(P)[i]
    pts = [(0, 0), (W, 0), (W, t), (a, H - t), (W, H - t), (W, H), (0, H), (0, H - t), (W - a, t), (0, t)]
    sl = P["sl"]
    return [(round(x0 + x + sl * (H - y), 2), round(-yb - H + y, 2)) for x, y in pts]


def bar(P, i, top, f0=0.0, f1=1.0, inset=0.0):
    """One bar's strip (top or bottom), between f0 / f1 of its thickness (0 = upper edge), inset px at the ends."""
    H = P["H"][i]
    W = H * P["wr"]
    t = H * P["t"]
    x0, yb = at(P)[i]
    y0 = 0 if top else H - t
    ya, yb2 = y0 + t * f0, y0 + t * f1
    pts = [(inset, ya), (W - inset, ya), (W - inset, yb2), (inset, yb2)]
    sl = P["sl"]
    return [(round(x0 + x + sl * (H - y), 2), round(-yb - H + y, 2)) for x, y in pts]


def joints(P):
    out = {"body": (0.0, -(at(P)[2][1] + P["H"][2]) / 2)}
    for i, (x0, yb) in enumerate(at(P)):
        H = P["H"][i]
        out[f"piece_{i + 1}"] = (round(x0 + H * P["wr"] / 2 + P["sl"] * H / 2, 2), round(-yb - H / 2, 2))
    return out


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def draw_rounded(r, J, P):
    part(r, J, "body")
    for i in range(3):
        part(r, J, f"piece_{i + 1}").poly(soft(letter(P, i), 5 + 2 * i, count=40), "$letter", smooth=True)


def pieces(P, i):
    """The Z as three convex pieces (top bar, diagonal, bottom bar), for the chord shade."""
    H = P["H"][i]
    W = H * P["wr"]
    t = H * P["t"]
    a = t * 1.25
    x0, yb = at(P)[i]
    loc = [[(0, 0), (W, 0), (W, t), (0, t)], [(W - a, t), (W, t), (a, H - t), (0, H - t)],
           [(0, H - t), (W, H - t), (W, H), (0, H)]]
    return [[(x0 + x, -yb - H + y) for x, y in pc] for pc in loc]


def draw_simple(r, J, P):
    part(r, J, "body")
    for i in range(3):
        part(r, J, f"piece_{i + 1}").poly(letter(P, i), "$letter")
        H = P["H"][i]
        x0, yb = at(P)[i]
        W = H * P["wr"]
        a, b = (x0 + W * P["cut"], -yb + 2), (x0 + W + 2 + W * P["cut"], -yb - H * (1 - P["cut"]))
        for pc in pieces(P, i):
            lit, dark = chord_split(pc, a, b, least=6)
            if dark:
                r.poly(dark, "$letter.shade", stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body")
    for i in range(3):
        part(r, J, f"piece_{i + 1}").poly(letter(P, i), "$letter")
        r.poly(bar(P, i, False, 0.55, 1.0, 1.2), "$letter.shade", stroke="none")
        r.poly(bar(P, i, True, 0.6, 1.0, 1.2), "$letter.shade", stroke="none")
    g = bar(P, 2, True, 0.2, 0.44, P["H"][2] * 0.1)
    (x0, y0), (x1, _), (x2, y2), (x3, _) = g
    my = (y0 + y2) / 2
    x1 = x0 + (x1 - x0) * 0.62
    x2 = x3 + (x2 - x3) * 0.62
    r.poly([(x0 - 2, my), (x0 + 6, y0), (x1, y0), (x1 + 6, my), (x2, y2), (x3 + 6, y2)], "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"letter": "#3d8bff", "line": "#143468"},
    "simple": {"letter": "#3d8bff", "line": "#24549a"},
    "professional": {"letter": "#4a8fd8", "line": "#17324f"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "three fat soft Z letters", "simple": "three crisp Z letters with a straight-chord shade",
        "professional": "three slim italic Z letters, shaded under the bars, with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("ZZZ", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} zzz: {LOOK[style]}, small at the lower left rising up to the "
                             "right. Each letter its own piece (ripple bobs them one after another; float / pulse move the whole mark). No face. An effect "
                             "beside a sleeping character: attach it to the head, point top, offset up and to the "
                             "side. Nominal size: scale it in the scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "zzz"),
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
        sheet.save(os.path.join(a.out, f"zzz-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
