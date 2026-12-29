#!/usr/bin/env python3
"""Privacy curtain (ward cubicle curtain) in every style (room fixture, kit: _fixture.py): a steel track with gliders, a
pale mesh strip, a pleated green cloth drawn along it, a hem band.

- ``SKELETON``: body (track, gliders) + cloth (mesh, pleats, hem; pivot at the track).

Real size 130 x 205 x 12 cm; hangs on a wall (mount 20 cm above the floor).

    python scripts/dev/assets/items/privacy_curtain.py              # check sheets
    python scripts/dev/assets/items/privacy_curtain.py --save       # write the packs whose self-check is clear
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="privacy_curtain", name="privacy curtain", group="objects", subgroup="medical",
            tags=["privacy curtain", "cubicle curtain", "curtain", "hospital", "ward", "screen", "medical", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 205, "w": 132, "d": 12}, drawn="front",
            main="cloth", tier=2, aliases=["cubicle curtain", "ward curtain", "hospital curtain"])

SKELETON = {"body": (None, 0, "body"), "cloth": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 190, "H": 300, "t": 10, "gap": 11, "mesh": 44, "n": 6, "wave": 7, "hem": 0},
    "simple": {"W": 190, "H": 300, "t": 9, "gap": 10, "mesh": 44, "n": 6, "wave": 6, "hem": 0},
    "professional": {"W": 192, "H": 300, "t": 6, "gap": 9, "mesh": 46, "n": 9, "wave": 4, "hem": 0},
}

COLOURS = {
    "rounded": {"cloth": "#7fd08c", "mesh": "#e4f6ee", "metal": "#b8c2cc", "line": "#2c4a4a"},
    "simple": {"cloth": "#5cc470", "mesh": "#def3ea", "metal": "#a9b3bd", "line": "#35595a"},
    "professional": {"cloth": "#5fa56e", "mesh": "#dde8e2", "metal": "#b7bfc7", "line": "#35494a"},
}


def joints(P):
    return {"body": (0.0, 0.0), "cloth": (0.0, -float(P["H"] - P["t"] - P["gap"]))}


def _body(r, style, P):
    W, H, t, gap, n = P["W"], P["H"], P["t"], P["gap"], P["n"]
    w = W - 16
    for i in range(n):
        x = -w / 2 + w * (i + 0.5) / n
        r.rrect(x - 4.5, -H + t - 1, 9, gap + 5, 2 if style == "rounded" else 0, "$metal")
    slab(r, style, -W / 2, -H, W, t, "$metal", shade=False)


def _cloth(r, style, P):
    """One outline whose hem waves pleat by pleat; each pleat's turned side is a shade band."""
    W, H, n, a, mesh = P["W"] - 16, P["H"], P["n"], P["wave"], P["mesh"]
    top = -H + P["t"] + P["gap"]
    p = W / n
    hem = []
    for i in range(n):
        x = W / 2 - i * p
        hem += [[x, -a], [x - p * 0.3, 0.0], [x - p * 0.7, 0.0]]
    hem.append([-W / 2, -a])
    if style == "simple":
        hem = [q for i in range(n) for q in ([W / 2 - i * p, -a], [W / 2 - (i + 0.5) * p, 0.0])] + [[-W / 2, -a]]
    poly(r, style, [[-W / 2, top], [W / 2, top]] + hem, "$cloth", rad=3.0)
    for i in range(n):
        x = -W / 2 + i * p
        y0 = top + mesh
        if style == "simple":
            r.poly([[x + p * 0.5, y0], [x + p - 1.5, y0], [x + p - 1.5, -a - 2], [x + p * 0.5, -2.5]], "$cloth.shade",
                   stroke="none")
        elif style == "rounded":
            r.rrect(x + p * 0.66, y0 + 5, p * 0.29, H - (H + y0) - a - 12, p * 0.12, "$cloth.shade", stroke="none")
        else:
            r.poly([[x + p * 0.62, y0], [x + p - 1.2, y0], [x + p - 1.2, -a - 1.5], [x + p * 0.55, -2]], "$cloth.shade",
                   stroke="none")
            r.poly([[x + p * 0.12, y0], [x + p * 0.32, y0], [x + p * 0.28, -a - 1.5], [x + p * 0.14, -a - 1.5]],
                   "$cloth.light", stroke="none")
    slab(r, style, -W / 2, top, W, mesh, "$mesh", shade=False)


DRAW = (("body", _body), ("cloth", _cloth))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Privacy curtain", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} privacy curtain seen front-on: a pleated green ward curtain with a pale mesh strip at its top, hanging from a steel track. Room fixture: hangs on a wall beside a bed."
    return r


if __name__ == "__main__":
    sys.exit(run("privacy_curtain", build))
