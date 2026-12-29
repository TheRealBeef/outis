#!/usr/bin/env python3
"""Cabin windows and lockers in every style: a room fixture (kit: _fixture.py, guide: Making interiors).

A section of an airliner's side wall: three round-cornered windows (one shade half down), the lamp strip and two
overhead lockers. Sections sit side by side. Real size 160 x 101 cm, mounted 107 cm up.

    python scripts/dev/assets/items/cabin_windows.py --save
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, slab, run  # noqa: E402


def box(r, style, x, y, w, h, fill, **kw):
    """A small plain block (rounded: soft corners)."""
    r.rrect(x, y, w, h, min(3.0, w / 2, h / 2) if style == "rounded" else 0, fill, **kw)


META = dict(id="cabin_windows", name="cabin windows", group="objects", subgroup="household",
            tags=["cabin windows", "plane window", "aircraft window", "overhead locker", "overhead bin", "cabin wall",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 101, "w": 160, "d": 30}, drawn="front",
            main="locker", tier=2, aliases=["airplane window", "overhead lockers", "plane windows"])

SKELETON = {"body": (None, 0, "body"), "lockers": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 240, "H": 152, "L": 70, "ww": 44, "wh": 56, "f": 7, "r": 18},
    "simple": {"W": 240, "H": 152, "L": 68, "ww": 42, "wh": 56, "f": 6, "r": 14},
    "professional": {"W": 240, "H": 152, "L": 66, "ww": 38, "wh": 56, "f": 5, "r": 14},
}

COLOURS = {
    "rounded": {"locker": "#f4f7fa", "panel": "#dfe7ee", "frame": "#ffffff", "sky": "#8fd0ff", "cloud": "#ffffff",
                "lamp": "#ffe27a", "metal": "#9aa7b4", "line": "#44546a"},
    "simple": {"locker": "#eef2f6", "panel": "#d5dee7", "frame": "#fbfcfd", "sky": "#6fc0fb", "cloud": "#ffffff",
               "lamp": "#ffd84d", "metal": "#8d9aa8", "line": "#51637a"},
    "professional": {"locker": "#e9ecef", "panel": "#d3d9df", "frame": "#f4f5f6", "sky": "#86b4d8", "cloud": "#eef4f8",
                     "lamp": "#f3dc94", "metal": "#8b949d", "line": "#48525d"},
}


def joints(P):
    return {"body": (0.0, 0.0), "lockers": (0.0, -float(P["H"] - P["L"]))}


def cut(r, style, x, y, w, h, rad, fill, **kw):
    """The window outline: round corners, simple cuts them straight."""
    if style != "simple":
        r.rrect(x, y, w, h, rad, fill, **kw)
        return
    c = rad * 0.7
    r.poly([[x + c, y], [x + w - c, y], [x + w, y + c], [x + w, y + h - c], [x + w - c, y + h], [x + c, y + h],
            [x, y + h - c], [x, y + c]], fill, **kw)


def _body(r, style, P):
    W, H, L, ww, wh, f, rad = (P[k] for k in ("W", "H", "L", "ww", "wh", "f", "r"))
    box(r, style, -W / 2, -(H - L) - 6, W, H - L + 6, "$panel")
    for i in (-1, 0, 1):
        x, y = i * W / 3 - ww / 2, -wh - 7
        cut(r, style, x, y, ww, wh, rad, "$frame")
        gx, gy, gw, gh, gr = x + f, y + f, ww - 2 * f, wh - 2 * f, max(4, rad - f)
        cut(r, style, gx, gy, gw, gh, gr, "$sky", stroke_width=LINE_W[style] * 0.7)
        cy = gy + gh * (0.72 if i else 0.8)
        if style == "rounded":
            r.ellipse(gx + gw * 0.5, cy, gw * 0.34, 5, "$cloud", stroke="none")
            r.circle(gx + gw * 0.45, cy - 4, 5, "$cloud", stroke="none")
        elif style == "simple":
            poly(r, style, [[gx + 3, cy + 3], [gx + gw * 0.35, cy - 6], [gx + gw * 0.6, cy - 3], [gx + gw - 3, cy + 3]], "$cloud",
                   stroke="none")
        else:
            r.ellipse(gx + gw * 0.45, cy, gw * 0.36, 3, "$cloud", stroke="none")
            r.ellipse(gx + gw * 0.6, cy - 4, gw * 0.24, 2.6, "$cloud", stroke="none")
            poly(r, style, [[gx + gw * 0.55, gy + 4], [gx + gw * 0.75, gy + 4], [gx + gw * 0.35, gy + gh * 0.5],
                    [gx + gw * 0.2, gy + gh * 0.5]], "$sky.light", stroke="none")
        if i == 1:
            cut(r, style, gx, gy, gw, gh * 0.46, min(gr, gh * 0.2), "$frame.shade", stroke_width=LINE_W[style] * 0.7)


def _lockers(r, style, P):
    W, H, L = P["W"], P["H"], P["L"]
    slab(r, style, -W / 2, -(H - L) - 3, W, 9, "$panel.shade", shade=False)
    for i in (-1, 1):
        for k in (-1, 1):
            r.circle(i * W / 4 + k * 12, -(H - L) + 1.5, 3.6, "$lamp", stroke_width=LINE_W[style] * 0.5)
    for i in (0, 1):
        x, w, y, h = -W / 2 + i * W / 2, W / 2, -H, L - 3
        if style == "rounded":
            r.rrect(x, y, w, h, 12, "$locker")
            r.rrect(x + 5, y + h * 0.74, w - 10, h * 0.2, 6, "$locker.shade", stroke="none")
        elif style == "simple":
            r.rect(x, y, w, h, "$locker")
            r.rect(x + 1.5, y + h * 0.72, w - 3, h * 0.28 - 1.5, "$locker.shade", stroke="none")
        else:
            slab(r, style, x, y, w, h, "$locker", gloss=True)
            box(r, style, x + 2, y + h * 0.78, w - 6, 3, "$locker.shade", stroke="none")
        box(r, style, x + w / 2 - 13, y + h * 0.84 - 4, 26, 8, "$metal")


DRAW = (("body", _body), ("lockers", _lockers))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig('Cabin windows', "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} section of an airliner cabin wall seen front-on: three windows onto blue sky and cloud, one with its shade half down, a strip of reading lamps and two overhead lockers. Room fixture: hangs on the back wall over the seats; sections join side by side."
    return r


if __name__ == "__main__":
    sys.exit(run('cabin_windows', build))
