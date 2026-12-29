#!/usr/bin/env python3
"""Exit sign in every style: a room fixture (kit: _fixture.py, guide: Making interiors).

A green lit box with white EXIT letters on two rods from the ceiling. Real size 48 x 26 cm, ceiling slot.

    python scripts/dev/assets/items/exit_sign.py --save
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run  # noqa: E402


def box(r, style, x, y, w, h, fill, **kw):
    """A small plain block (rounded: soft corners)."""
    r.rrect(x, y, w, h, min(3.0, w / 2, h / 2) if style == "rounded" else 0, fill, **kw)


META = dict(id="exit_sign", name="exit sign", group="objects", subgroup="household",
            tags=["exit sign", "exit", "way out", "emergency exit", "fire exit", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 26, "w": 48, "d": 8}, drawn="front",
            main="box", tier=2, aliases=["emergency exit sign", "fire exit sign"])

SKELETON = {"body": (None, 0, "body"), "letters": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 220, "B": 92, "H": 119, "r": 16, "t": 12, "lh": 50, "lw": 32, "gap": 15},
    "simple": {"W": 220, "B": 92, "H": 119, "r": 5, "t": 11, "lh": 52, "lw": 32, "gap": 15},
    "professional": {"W": 220, "B": 90, "H": 119, "r": 3, "t": 9, "lh": 52, "lw": 32, "gap": 16},
}

COLOURS = {
    "rounded": {"box": "#35b56a", "letter": "#ffffff", "metal": "#8f9ba7", "line": "#1c4a33"},
    "simple": {"box": "#22b05f", "letter": "#ffffff", "metal": "#8591a0", "line": "#1d5638"},
    "professional": {"box": "#2a7d4f", "letter": "#f6faf7", "metal": "#7f8993", "line": "#21402f"},
}


def joints(P):
    return {"body": (0.0, 0.0), "letters": (0.0, -P["B"] / 2)}


def _body(r, style, P):
    W, B, H = P["W"], P["B"], P["H"]
    for x in (-W * 0.3, W * 0.3):
        box(r, style, x - 4, -H, 8, H - B + 6, "$metal")
    r.rrect(-W / 2, -B, W, B, P["r"], "$box")
    if style == "simple":
        poly(r, style, [[W * 0.2, -1.5], [W / 2 - 1.5, -B * 0.62], [W / 2 - 1.5, -1.5]], "$box.shade", stroke="none")
    elif style == "professional":
        r.rrect(-W / 2 + 6, -B + 6, W - 12, B - 12, 2, "$box", stroke="$letter", stroke_width=2)
        poly(r, style, [[-W / 2 + 9, -B + 9], [-W * 0.3, -B + 9], [-W / 2 + 9, -B * 0.55]], "$box.light", stroke="none")
    else:
        r.rrect(-W / 2 + 8, -16, W - 16, 9, 4, "$box.shade", stroke="none")


def _letters(r, style, P):
    t, h, w, g = P["t"], P["lh"], P["lw"], P["gap"]
    x = -(3 * w + t + 3 * g) / 2
    y0, y1 = -P["B"] / 2 - h / 2, -P["B"] / 2 + h / 2
    soft = style == "rounded"

    def bar(a, b):
        if soft:
            r.capsule(a, b, t / 2, fill="$letter", stroke="none")
        else:
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = (dx * dx + dy * dy) ** 0.5
            ux, uy = dx / n * t / 2, dy / n * t / 2
            a, b = (a[0] - ux, a[1] - uy), (b[0] + ux, b[1] + uy)
            poly(r, style, [[a[0] - uy, a[1] + ux], [b[0] - uy, b[1] + ux], [b[0] + uy, b[1] - ux], [a[0] + uy, a[1] - ux]],
                   "$letter", stroke="none")
    e = t / 2
    top, bot, mid = y0 + e, y1 - e, (y0 + y1) / 2
    bar((x + e, top), (x + e, bot))
    for y, k in ((top, 1), (mid, 0.82), (bot, 1)):
        bar((x + e, y), (x + w * k - e, y))
    x += w + g
    bar((x + e, top), (x + w - e, bot))
    bar((x + w - e, top), (x + e, bot))
    x += w + g
    bar((x + e, top), (x + e, bot))
    x += t + g
    bar((x + e, top), (x + w - e, top))
    bar((x + w / 2, top), (x + w / 2, bot))


DRAW = (("body", _body), ("letters", _letters))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig('Exit sign', "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} exit sign seen front-on: a green lit box with white EXIT letters on two short rods from the ceiling. Room fixture: the ceiling slot."
    return r


if __name__ == "__main__":
    sys.exit(run('exit_sign', build))
