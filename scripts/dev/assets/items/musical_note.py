#!/usr/bin/env python3
"""Musical note (one eighth note) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the oval note head + the stem) + prop (the flag, pivot at the stem top, so the
  default prop sway wags it), the same in every style; its default motion ``float`` (items row) bobs the mark;
- ``PROPS``: proportions per style (head size / tilt, stem width / height, flag reach);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/musical_note.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/musical_note.py --style simple --save

The mark: a tilted oval head at the lower left, a straight stem up its right side, one flag curling down to the
right from the stem top. Styles differ by shape language: rounded = a fat soft note (big oval head, pill stem,
plump curled flag), bright purple, thick deep ink, one soft crescent in the head's lower right; simple = a faceted
head, a straight block stem and a straight-cut flag, one straight chord shading the head's lower right;
professional = a slim engraved-looking note, a hard shade in the head's lower right and a white gloss streak on
its top left. No face, no ground shadow (items row). An effect like the emotion marks: attach it near a singing
or playing character's head ({"attach": {"to": <id>, "part": "head", "point": "top", "at": [dx, dy]}}, offset up
and to the facing side; mirror with scale_x -1). Nominal size h 20 cm: scale it in the scene.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, shade_split, soft, spline  # noqa: E402

META = dict(id="musical_note", name="musical note", emoji="1F3B5", group="objects", subgroup="music",
            tags=["musical note", "note", "music", "song", "sing", "melody", "tune", "effect", "symbol"],
            kind="prop", template="object_rigid", size_cm={"h": 20, "w": 12}, drawn="side", main="note", tier=1)

SKELETON = {"body": (None, 0), "prop": ("body", 1)}

PROPS = {
    "rounded": {"rx": 33, "ry": 24, "tilt": -22, "sw": 17, "top": -150,
                "flag": [(-9, 8), (-2, 4), (14, 12), (34, 30), (44, 54), (42, 74), (34, 56), (22, 42), (6, 36), (-8, 34)]},
    "simple": {"rx": 30, "ry": 21, "tilt": -22, "sw": 12, "top": -150,
               "flag": [(-2, 0), (8, 0), (32, 22), (42, 46), (40, 70), (28, 48), (12, 34), (-2, 34)]},
    "professional": {"rx": 27, "ry": 19, "tilt": -24, "sw": 6, "top": -152,
                     "flag": [(-2, 0), (6, 6), (24, 22), (40, 40), (44, 62), (36, 86), (38, 64), (30, 46),
                              (14, 34), (-2, 28)]},
}


def head_c(P):
    return (0.0, -P["ry"] - 2.0)


def stem_x(P):
    """Stem's left x: its right edge sits on the head's right flank (a little inside the tilted rim)."""
    t = math.radians(P["tilt"])
    w = math.hypot(P["rx"] * math.cos(t), P["ry"] * math.sin(t))
    return w - P["sw"] - 1.0


def stem_base(P):
    return head_c(P)[1] - P["ry"] * 0.35


def oval(P, n=40, k=1.0):
    """Tilted head outline (n points), k scales the radii."""
    cx, cy = head_c(P)
    t = math.radians(P["tilt"])
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = P["rx"] * k * math.cos(a), P["ry"] * k * math.sin(a)
        out.append((round(cx + x * math.cos(t) - y * math.sin(t), 2), round(cy + x * math.sin(t) + y * math.cos(t), 2)))
    return out


def head_stem(P, n=72):
    """Head + stem as one outline (same-colour pieces merged: no inner line where the stem enters the head)."""
    x0, x1 = stem_x(P), stem_x(P) + P["sw"]
    cy = head_c(P)[1]
    pts = oval(P, n=n)
    pts = pts[n // 4:] + pts[:n // 4]
    up = [i for i, (x, y) in enumerate(pts) if y < cy and x0 <= x <= x1]
    a, b = min(up), max(up)
    ya, yb = pts[a][1], pts[b][1]
    return pts[:a] + [(round(x0, 2), ya), (round(x0, 2), float(P["top"])), (round(x1, 2), float(P["top"])),
                      (round(x1, 2), yb)] + pts[b + 1:]


def flag(P):
    x0 = stem_x(P) + P["sw"]
    return [(round(x0 + dx, 2), round(P["top"] + dy, 2)) for dx, dy in P["flag"]]


def joints(P):
    return {"body": head_c(P), "prop": (round(stem_x(P) + P["sw"] / 2, 2), float(P["top"]))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def draw_rounded(r, J, P):
    cx, cy = head_c(P)
    x0, sw = stem_x(P), P["sw"]
    part(r, J, "body")
    r.ellipse(cx, cy, P["rx"], P["ry"], "$note", rotate=P["tilt"])
    r.capsule([x0 + sw / 2, stem_base(P)], [x0 + sw / 2, P["top"] + sw / 2], sw / 2, fill="$note")
    r.poly(crescent(cx, cy, P["rx"] - 5, P["ry"] - 5, 10, 120, 8, rotate=P["tilt"]), "$note.shade", stroke="none", smooth=True)
    part(r, J, "prop").poly(spline(flag(P), per=6), "$note", smooth=True)


def draw_simple(r, J, P):
    cx, cy = head_c(P)
    x0, sw = stem_x(P), P["sw"]
    part(r, J, "body")
    head = oval(P, n=10)
    r.poly(head_stem(P, n=10), "$note")
    lit, dark = shade_split(head, (cx - P["rx"], cy + P["ry"] * 0.9), (cx + P["rx"] * 1.1, cy - P["ry"] * 0.6), least=6)
    if dark:
        r.poly(dark, "$note.shade", stroke="none")
    part(r, J, "prop").poly(flag(P), "$note")


def draw_professional(r, J, P):
    cx, cy = head_c(P)
    x0, sw = stem_x(P), P["sw"]
    part(r, J, "body")
    r.poly(head_stem(P), "$note")
    r.poly(crescent(cx, cy, P["rx"] - 2, P["ry"] - 2, 0, 150, 7, rotate=P["tilt"]), "$note.shade", stroke="none")
    t = math.radians(P["tilt"])
    pts = []
    for a in range(200, 262, 6):
        k = 0.72
        x, y = P["rx"] * k * math.cos(math.radians(a)), P["ry"] * k * math.sin(math.radians(a))
        pts.append((cx + x * math.cos(t) - y * math.sin(t), cy + x * math.sin(t) + y * math.cos(t)))
    r.poly(_streak(pts, 3.2), "#ffffff", stroke="none")
    part(r, J, "prop").poly(spline(flag(P), per=6), "$note")


def _streak(pts, w):
    """A lens-shaped streak round a centre line (thick in the middle, points at both ends)."""
    n = len(pts)
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        xa, ya = pts[max(i - 1, 0)]
        xb, yb = pts[min(i + 1, n - 1)]
        dx, dy = xb - xa, yb - ya
        d = math.hypot(dx, dy) or 1.0
        h = w * math.sin(math.pi * i / (n - 1)) / 2
        left.append((round(x - dy / d * h, 2), round(y + dx / d * h, 2)))
        right.append((round(x + dy / d * h, 2), round(y - dx / d * h, 2)))
    return left + right[::-1]


COLOURS = {
    "rounded": {"note": "#9b6bff", "line": "#2e1470"},
    "simple": {"note": "#9b6bff", "line": "#4a2a99"},
    "professional": {"note": "#7b5ea8", "line": "#312643"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft purple eighth note (big oval head, pill stem, plump curled flag)",
        "simple": "a crisp purple eighth note (faceted head, block stem, straight-cut flag) with a straight-chord shade",
        "professional": "a slim purple eighth note, shaded at the head's lower right, with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Musical note", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    if style == "professional":
        r.data["merge_outline"] = ["prop"]
    r.ground()
    _b = __import__("outis_anim").bounds(r.shapes())
    r.wear("head", "top", fit=0.45, fit_to="head", spot=((_b[0] + _b[2]) / 2 - 0.83 * (_b[2] - _b[0]), 0.27 * (_b[3] - _b[1])))
    r.data["description"] = (f"{style.capitalize()} musical note: {LOOK[style]}. The flag is the prop part (pivot "
                             "at the stem top: sway wags it); float / pulse move the whole note. No face, no ground "
                             "shadow. An effect like the emotion marks, for singing or music: "
                             + r.wear_text().replace("Wearable", "Attachable").replace(
                                 "puts it on", "floats it up beside the head") + " Nominal size: the fit sizes it.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "musical_note"),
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
        sheet.save(os.path.join(a.out, f"musical_note-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
