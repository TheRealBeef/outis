#!/usr/bin/env python3
"""Cabin curtain in every style: a room fixture (kit: _fixture.py, guide: Making interiors).

The doorway between two parts of a cabin (or to the galley): a frame, steel galley lockers seen through it, the
curtain drawn to one side. Walk-through. Real size 92 x 196 cm.

    python scripts/dev/assets/items/cabin_curtain.py --save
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


META = dict(id="cabin_curtain", name="cabin curtain", group="objects", subgroup="household",
            tags=["cabin curtain", "galley", "galley curtain", "doorway curtain", "aisle curtain", "doorway", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 196, "w": 92, "d": 12}, drawn="front",
            main="cloth", tier=2, aliases=["galley doorway", "galley curtain"])

SKELETON = {"body": (None, 0, "body"), "cloth": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 140, "H": 298, "f": 12, "n": 4, "cw": 62, "wave": 7},
    "simple": {"W": 140, "H": 298, "f": 11, "n": 4, "cw": 60, "wave": 7},
    "professional": {"W": 140, "H": 298, "f": 8, "n": 6, "cw": 60, "wave": 4},
}

COLOURS = {
    "rounded": {"cloth": "#4a6fd0", "frame": "#f1f4f7", "steel": "#c3ccd5", "deep": "#6d7a88", "tie": "#ffcf5a",
                "metal": "#8f9ba7", "line": "#26355f"},
    "simple": {"cloth": "#3a62c4", "frame": "#e8edf2", "steel": "#b7c1cb", "deep": "#657281", "tie": "#ffc83d",
               "metal": "#85919d", "line": "#2c3f70"},
    "professional": {"cloth": "#38508c", "frame": "#e3e7ea", "steel": "#aeb6be", "deep": "#59636e", "tie": "#c9a45a",
                     "metal": "#7f8993", "line": "#2b3448"},
}


def joints(P):
    return {"body": (0.0, 0.0), "cloth": (-P["W"] / 2 + P["f"], -float(P["H"] - P["f"]))}


def _body(r, style, P):
    W, H, f = P["W"], P["H"], P["f"]
    slab(r, style, -W / 2, -H, W, H, "$frame", shade=False)
    x, y, w = -W / 2 + f, -H + f, W - 2 * f
    box(r, style, x, y, w, H - f, "$deep")
    gx, gw = x + w * 0.4, w * 0.6
    for i in range(3):
        slab(r, style, gx + 2, y + 24 + i * 56, gw - 4, 50, "$steel", shade=style != "rounded")
        box(r, style, gx + gw * 0.35, y + 32 + i * 56, gw * 0.4, 8, "$metal", stroke="none")
    slab(r, style, gx - 2, y + 24 + 3 * 56, gw + 1, 9, "$frame", shade=False)
    slab(r, style, gx + 2, y + 33 + 3 * 56, gw - 4, H - f - 33 - 3 * 56 - 6, "$steel", shade=style != "rounded")
    slab(r, style, x, y + 4, w, 8, "$metal", shade=False)


def _cloth(r, style, P):
    """Gathered at a tie at 0.58 of its height; the pleats run into it."""
    W, H, f, n, cw, a = (P[k] for k in ("W", "H", "f", "n", "cw", "wave"))
    x, top, tie = -W / 2 + f, -H + f + 8, -H * 0.42
    k = 0.52
    hem = [q for i in range(n) for q in ([x + cw * 0.86 * (1 - i / n), -a - 3], [x + cw * 0.86 * (1 - (i + 0.5) / n), -3])]
    poly(r, style, [[x, top], [x + cw, top], [x + cw * 0.9, top + (tie - top) * 0.6], [x + cw * k, tie]] + hem
         + [[x, -a - 3]], "$cloth", rad=4.0)
    p = cw / n
    for i in range(n):
        u, v = x + p * (i + 0.55), x + p * (i + 0.9)
        um, vm = x + (u - x) * k, x + (v - x) * k
        ub, vb = x + (u - x) * 0.84, x + (v - x) * 0.84
        if i == n - 1:
            v, vm = v - 3, vm - 2
        tones = [("$cloth.shade", u, v, um, vm, ub, vb)]
        if style == "professional":
            s = p * 0.4
            tones.append(("$cloth.light", u - s, u - s + 4, um - s * k, um - s * k + 2.4, ub - s * 0.84, ub - s * 0.84 + 4))
        for tone, a1, b1, a2, b2, a3, b3 in tones:
            mid = top + (tie - top) * 0.6
            sh = 0.93
            poly(r, style, [[a1, top + 4], [b1, top + 4], [x + (b1 - x) * sh * 0.95, mid], [b2, tie], [b3, -a - 6], [a3, -a - 6], [a2, tie],
                    [x + (a1 - x) * sh * 0.95, mid]], tone, stroke="none")
    slab(r, style, x - 1, tie - 6, cw * k + 5, 12, "$tie", shade=False)


DRAW = (("body", _body), ("cloth", _cloth))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig('Cabin curtain', "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} cabin doorway seen front-on: a pale frame, the steel galley lockers seen through it and a deep blue curtain drawn to one side. Room fixture: a walk-through doorway on a wall."
    return r


if __name__ == "__main__":
    sys.exit(run('cabin_curtain', build))
