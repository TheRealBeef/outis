#!/usr/bin/env python3
""""upright piano" in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the case) + desk (the open sheet music) + keys (the keyboard, the part to play on) +
  cheeks (side view only: the block in front of the keys) + pedals + piece_1-3 (notes);
- ``PROPS``: per style the case's edges, how many white keys, the notes;
- views: front (drawn) and side: there the keyboard is on the LEFT, for a player who sits on its left facing right;
- states silent, playing (some keys down, three notes over it; ripple bobs them in turn).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds  # noqa: E402

from _tool_kit import LINE_W, cli, dark, face, hull, note  # noqa: E402

META = dict(id="piano", name="piano", group="objects", subgroup="musical-instrument",
            tags=["piano", "upright piano", "keys", "keyboard", "music", "instrument", "play", "pianist"],
            kind="object", template="object_rigid", drawn="front", main="case", tier=1,
            aliases=["upright piano", "pianoforte"])

SKELETON = {"body": (None, 0, "body"), "desk": ("body", 2, None), "keys": ("body", 3, None),
            "cheeks": ("body", 4, None), "pedals": ("body", 5, None), "piece_1": ("body", 6, None),
            "piece_2": ("body", 6, None), "piece_3": ("body", 6, None)}
REAL_H, REAL_W, REAL_D = 122.0, 150.0, 62.0
H, W, D = 170.0, 209.0, 90.0
KY, KH, SH = -96.0, 19.0, 12.0  # keyboard top, the keys' drawn depth, the shelf's front

PROPS = {
    "rounded": {"rad": 12, "n": 10, "bk": 0.6, "note": 34, "over": 5, "lid": 13, "leg": 17},
    "simple": {"rad": 3, "n": 14, "bk": 0.58, "note": 32, "over": 5, "lid": 12, "leg": 15},
    "professional": {"rad": 5, "n": 15, "bk": 0.58, "note": 29, "over": 4, "lid": 8, "leg": 11},
}
COLOURS = {
    "rounded": {"case": "#c1632f", "keys": "#fffaf2", "black": "#4a4f5a", "brass": "#ffd23f", "paper": "#fffaf2",
                "ink2": "#9aa3ad", "note": "#3d8bff", "line": "#54260f"},
    "simple": {"case": "#bd6a38", "keys": "#fbf8f3", "black": "#4a4f5a", "brass": "#ffd23f", "paper": "#fbf8f3",
               "ink2": "#9aa3ad", "note": "#3d8bff", "line": "#74401f"},
    "professional": {"case": "#8a4b2c", "keys": "#f6f5f2", "black": "#30343b", "brass": "#d3ab4a", "paper": "#f6f5f2",
                     "ink2": "#9b9ea3", "note": "#3a7cc4", "line": "#3d2013"},
}
BLACK_AFTER = {0, 1, 3, 4, 5}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def panel(r, style, x0, y0, x1, y1):
    """A sunk case panel."""
    face(r, style, box(x0, y0, x1, y1), "$case.shade", 6)
    if style == "professional":
        face(r, style, box(x0 + 2, y0 + 2.4, x1, y1), "$case", 2)
        face(r, style, box(x0 + 5, y0 + 5.5, x0 + (x1 - x0) * 0.4, y0 + 8.3), "$case.light", 0)
    elif style == "simple":
        dark(r, box(x0 + 4, y0 + 4, x1, y1), (x0 + 4, y1 + 60), (x1 + 30, y0 - 20), "$case", 4)


def keyboard(r, style, P, down=False):
    """White keys, blacks in twos and threes; ``down`` = some keys pressed."""
    x0, x1 = -W / 2 + 14, W / 2 - 14
    n = P["n"]
    w = (x1 - x0) / n
    pro = style == "professional"
    if not pro:
        r.poly(box(x0, KY, x1, KY + KH), "$ink2", stroke="none")
    gap = 0 if pro else 1.1
    for i in range(n):
        r.poly(box(x0 + i * w + gap, KY, x0 + (i + 1) * w - gap, KY + KH), "$keys", **({} if pro else {"stroke": "none"}))
    hit = {n // 5, n // 5 + 2, n * 3 // 5, n * 3 // 5 + 2} if down else set()
    for i in sorted(hit):
        r.poly(box(x0 + i * w, KY, x0 + (i + 1) * w, KY + KH), "$note", stroke="none", opacity=0.45)
    for i in range(n - 1):
        if i % 7 in BLACK_AFTER:
            c = x0 + (i + 1) * w
            face(r, style, box(c - w * 0.29, KY, c + w * 0.29, KY + KH * P["bk"]), "$black", 2)


def music(r, style, side=False):
    """The open sheets on the desk."""
    y1 = KY - 8
    if side:
        hull(r, style, [(-13, y1), (-7, y1), (-1, y1 - 34), (-6, y1 - 34)], "$paper", 2)
        return
    hull(r, style, [(-34, y1 - 34), (0, y1 - 31), (34, y1 - 34), (34, y1), (0, y1 + 3), (-34, y1)], "$paper", 3)
    t = 5.8 if style != "professional" else 2.8
    rows = 2 if style != "professional" else 4
    for s in (-1, 1):
        for i in range(rows):
            y = y1 - 25 + i * 24 / rows
            r.poly(box(min(s * 7, s * 27), y, max(s * 7, s * 27), y + t), "$ink2", stroke="none")


def front(r, J, style, P):
    w, rad, o, lid, leg = W / 2, P["rad"], P["over"], P["lid"], P["leg"]
    part(r, J, "body")
    hull(r, style, box(-w, -H + 3, w, 0), "$case", rad)
    panel(r, style, -w + 14, -H + lid + 7, w - 14, KY - 8)
    panel(r, style, -w + 14 + leg * 0.4, KY + KH + SH + 9, w - 14 - leg * 0.4, -17)
    hull(r, style, box(-w - o, -H, w + o, -H + lid), "$case", rad * 0.6)
    if style == "professional":
        face(r, style, box(-w + 4, -H + 1.6, -w * 0.1, -H + 4.6), "$case.light", 0)
    shelf = box(-w - o, KY - 3, w + o, KY + KH + SH)
    hull(r, style, shelf, "$case", rad * 0.6)
    face(r, style, box(-w - o + 2, KY + KH + SH - 7, w + o - 2, KY + KH + SH - 1), "$case.shade", 1)
    for s in (-1, 1):
        a, b = sorted((s * (w - 1), s * (w - 1 - leg)))
        hull(r, style, [(a, KY + KH + SH), (b, KY + KH + SH), (b, 0), (a, 0)], "$case", 4)
    part(r, J, "desk")
    music(r, style)
    part(r, J, "keys")
    keyboard(r, style, P)
    r.draw("played")
    keyboard(r, style, P, True)
    r.draw()
    part(r, J, "cheeks")
    part(r, J, "pedals")
    for x in ((-10, 10) if style != "professional" else (-13, 0, 13)):
        k = 5.5 if style != "professional" else 3.6
        hull(r, style, [(x - k * 0.7, -15), (x + k * 0.7, -15), (x + k, -4), (x - k, -4)], "$brass", 3)


def side(r, J, style, P):
    """Profile: the case at the right, the key shelf and its leg to the left."""
    rad, o, lid, leg = P["rad"], P["over"], P["lid"], P["leg"]
    x0, xc, x1 = -D / 2, -4.0, D / 2
    r.on("body", "side")
    hull(r, style, box(xc, -H + 3, x1, 0), "$case", rad)
    panel(r, style, xc + 9, -H + lid + 9, x1 - 8, KY - 4)
    panel(r, style, xc + 9, KY + KH + SH + 9, x1 - 8, -17)
    hull(r, style, box(xc - o, -H, x1 + 2, -H + lid), "$case", rad * 0.6)
    hull(r, style, box(x0, -10, xc + 12, 0), "$case", 4)
    hull(r, style, box(x0 + 3, KY + KH, x0 + 3 + leg * 0.75, -6), "$case", 4)
    hull(r, style, box(x0, KY + KH * 0.5, xc + 14, KY + KH + SH), "$case", rad * 0.6)
    face(r, style, box(x0 + 2, KY + KH + SH - 7, xc + 10, KY + KH + SH - 1), "$case.shade", 1)
    r.on("desk", "side")
    music(r, style, True)
    for name, down in (("side", False), ("played@side", True)):
        r.on("keys", name)
        kx0, kx1 = x0 + 5, xc - 1
        r.poly(box(kx0, KY + 1, kx1, KY + KH * 0.62), "$keys", **({} if style == "professional" else {"stroke": "none"}))
        if down:
            r.poly(box(kx0, KY + 1, kx0 + (kx1 - kx0) * 0.42, KY + KH * 0.62), "$note", stroke="none", opacity=0.45)
        face(r, style, box(kx0 + (kx1 - kx0) * 0.42, KY - 3, kx1, KY + 4), "$black", 2)
    r.on("cheeks", "side")
    hull(r, style, [(x0, KY + KH * 0.5), (x0 + 6, KY + KH * 0.42), (xc + 2, KY + KH * 0.42), (xc + 2, KY + KH + 3),
                    (x0, KY + KH + 3)], "$case", 4)
    r.on("pedals", "side")
    hull(r, style, [(xc + 2, -19), (xc + 2, -14), (xc - 14, -11), (xc - 14, -16)], "$brass", 2)
    r.draw()


LOOK = {"rounded": "a chunky toy piano with ten fat keys", "simple": "a crisp cut-card piano",
        "professional": "a real-ratio polished upright with slim keys"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Piano", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    ky = KY + KH * 0.4
    top = -H - P["note"] * 0.95
    J = {"body": [0.0, 0.0], "desk": [0.0, KY - 8], "keys": [0.0, ky], "cheeks": [0.0, ky], "pedals": [0.0, -15.0],
         "piece_1": [-52.0, top], "piece_2": [0.0, top - 14], "piece_3": [52.0, top]}
    front(r, J, style, P)
    side(r, J, style, P)
    for k in (1, 2, 3):
        pid = f"piece_{k}"
        part(r, J, pid)
        r.draw("note")
        note(r, style, *J[pid], P["note"])
        r.on(pid, "side")
        r.on(pid, "note@side")
        x = -22 + (k - 2) * 48
        note(r, style, x, J[pid][1], P["note"])
        r.draw()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1), "d": REAL_D}, **META)
    r.view("front", {})
    move = {"desk": -8.0, "keys": -26.0, "cheeks": -26.0, "pedals": -4.0, "piece_1": -70.0, "piece_2": -22.0, "piece_3": 26.0}
    r.view("side", {"body": {"swap": "side"}, **{p: {"swap": "side", "joint_x": x} for p, x in move.items()}})
    pcs = [f"piece_{k}" for k in (1, 2, 3)]
    r.state("silent", {"keys": {"swap": "plain"}, **{p: {"swap": "plain"} for p in pcs}})
    r.state("playing", {"keys": {"swap": "played"}, **{p: {"swap": "note"} for p in pcs}})
    r.state("silent@side", {"keys": {"swap": "side"}, **{p: {"swap": "side"} for p in pcs}})
    r.state("playing@side", {"keys": {"swap": "played@side"}, **{p: {"swap": "note@side"} for p in pcs}})
    r.data["description"] = (f"{style.capitalize()} upright piano, {REAL_H:g} cm tall: {LOOK[style]}, brown wood, sheet "
                             "music on the desk, brass pedals. Views front and side; in the side view the keyboard is on "
                             "the left, so the player sits on its left facing right (piano_stool). Reach for part keys "
                             "to play. States silent, playing (keys down, three notes; ripple bobs them).")
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
