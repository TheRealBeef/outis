#!/usr/bin/env python3
"""Tall office shelf with binders and boxes, front-on, in every style (room fixture kit: _fixture.py).

    python scripts/dev/assets/items/binder_shelf.py              # check sheets
    python scripts/dev/assets/items/binder_shelf.py --save       # write the packs whose self-check is clear

Real size 90 x 190 x 36 cm. Floor item: stands against the back wall.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab  # noqa: E402

META = dict(id="binder_shelf", name="binder shelf", group="objects", subgroup="office",
            tags=["binder shelf", "office shelf", "shelving", "binders", "ring binders", "archive", "office", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 190, "w": 90, "d": 36}, drawn="front",
            main="wood", tier=2, aliases=["office shelf", "filing shelf"])
ABOUT = ("tall office shelf seen front-on: four open shelves with rows of coloured ring binders, two archive boxes "
         "and a small plant. Room fixture: stands on the floor against the back wall.")

PROPS = {"rounded": {"W": 118, "H": 248, "T": 9, "bw": 15.0}, "simple": {"W": 118, "H": 248, "T": 7, "bw": 13.5},
         "professional": {"W": 118, "H": 248, "T": 4.5, "bw": 11.0}}
COLOURS = {
    "rounded": {"wood": "#d9a066", "back": "#8a6240", "b1": "#3f8fd2", "b2": "#e0544a", "b3": "#4fa866",
                "b4": "#f2b53d", "label": "#ffffff", "box": "#ecd9b8", "leaf": "#4cae5f",
                "line": "#3a2c22"},
    "simple": {"wood": "#d39a5c", "back": "#8c6846", "b1": "#3b7ac6", "b2": "#d64f45", "b3": "#4a9c5f",
               "b4": "#e9ab3a", "label": "#fbfaf6", "box": "#e3d0ae", "leaf": "#4a9c5f",
               "line": "#5a4a3c"},
    "professional": {"wood": "#b58657", "back": "#6f5138", "b1": "#33567d", "b2": "#97423a", "b3": "#3f6e50",
                     "b4": "#c39a45", "label": "#f3f1ea", "box": "#cdbb9b", "leaf": "#44804f",
                     "line": "#3d3a36"},
}


def _binders(r, style, x, foot, colours, bw, h):
    for i, c in enumerate(colours):
        bx = x + i * bw
        r.rect(bx, foot - h, bw - 0.6, h, f"${c}", r=3 if style == "rounded" else 0, stroke_width=1.6)
        r.rect(bx + bw * 0.22, foot - h * 0.82, bw * 0.5, h * 0.26, "$label", r=1 if style == "rounded" else 0,
               stroke="none")


def _box(r, style, x, foot, w, h):
    slab(r, style, x, foot - h, w, h, "$box", shade=style != "rounded")
    slab(r, style, x - 1.5, foot - h - 2, w + 3, 9, "$box", shade=False)
    r.rrect(x + w * 0.32, foot - h * 0.58, w * 0.36, 7, 1 if style == "simple" else 3, "$line", stroke="none")


def _body(r, style, P):
    W, H, T, bw = P["W"], P["H"], P["T"], P["bw"]
    x0 = -W / 2
    slab(r, style, x0, -H, W, H, "$wood", shade=False)
    r.rect(x0 + T, -H + T, W - 2 * T, H - 2 * T - 5, "$back", r=3 if style == "rounded" else 0, stroke_width=1.6)
    n = 4
    ph = (H - 2 * T - 5 - (n - 1) * T) / n
    feet = [-H + T + ph + i * (ph + T) for i in range(n)]
    L, inner = x0 + T + 1.5, W - 2 * T - 3
    h = ph * 0.8
    k = int(inner // bw)
    rows = ("b1 b1 b1 b2 b2 b4 b4 b1 b1 b1", "b3 b3 b4 b4 b4 b2 b2 b3 b3 b3")
    _binders(r, style, L, feet[1], rows[0].split()[:k], bw, h)
    half = int((inner - 46) // bw)
    _binders(r, style, L, feet[0], ["b3", "b3", "b2", "b1", "b1", "b4"][:half], bw, h)
    _binders(r, style, L + inner - half * bw, feet[2], ["b2", "b4", "b4", "b1", "b1", "b3"][:half], bw, h)
    _box(r, style, L + 2, feet[2], 40, ph * 0.62)
    bw2 = inner / 2 - 6
    _box(r, style, L + 3, feet[3], bw2, ph * 0.7)
    _box(r, style, L + inner / 2 + 3, feet[3], bw2, ph * 0.7)
    px, pf = L + inner - 21, feet[0]  # the plant on the top shelf
    for dx, dy in ((-13, -29), (13, -29), (0, -37)):
        r.poly([[px - 4, pf - 13], [px + dx - 5, pf + dy * 0.75], [px + dx, pf + dy], [px + dx + 5, pf + dy * 0.75],
                [px + 4, pf - 13]], "$leaf", smooth=style == "rounded", stroke_width=1.6)
    poly(r, style, [[px - 11, pf - 16], [px + 11, pf - 16], [px + 8, pf], [px - 8, pf]], "$b2", rad=2.0,
         stroke_width=1.6)
    for f in feet[:-1]:
        r.rect(x0 + T, f, W - 2 * T, T, "$wood", r=2 if style == "rounded" else 0, stroke_width=1.6)
    if style == "professional":
        for f in feet[:-1]:
            r.rect(x0 + T, f + T, W - 2 * T, 3, "$back.shade", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig(META["name"].capitalize(), "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    _body(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} " + ABOUT
    return r


if __name__ == "__main__":
    sys.exit(run(META["id"], build))
