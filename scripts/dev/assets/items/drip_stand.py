#!/usr/bin/env python3
"""Drip stand (IV pole) in every style (room fixture, kit: _fixture.py): a wheeled star base, a steel pole with a hook
bar, a fluid bag with its drip chamber and tube, a small infusion pump on the pole.

- ``SKELETON``: body (base, pole, hooks) + pump + bag (hangs from the hook, pivot there) + tube.

Real size 195 x 56 x 50 cm; stands in a floor_back_* slot beside a bed.

    python scripts/dev/assets/items/drip_stand.py              # check sheets
    python scripts/dev/assets/items/drip_stand.py --save       # write the packs whose self-check is clear
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="drip_stand", name="drip stand", group="objects", subgroup="medical",
            tags=["drip stand", "iv pole", "drip", "infusion", "hospital", "medical", "ward", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 195, "w": 62, "d": 50}, drawn="front",
            main="fluid", tier=2, aliases=["iv stand", "iv pole", "infusion stand", "iv drip"])

SKELETON = {"body": (None, 0, "body"), "pump": ("body", 1, None), "tube": ("body", 2, None), "bag": ("body", 3, None)}

PROPS = {
    "rounded": {"H": 292, "W": 90, "t": 9, "arm": 32, "bw": 42, "bh": 66, "pump": 44, "wheel": 7.5, "tube": 5},
    "simple": {"H": 290, "W": 92, "t": 8, "arm": 32, "bw": 40, "bh": 66, "pump": 42, "wheel": 7, "tube": 4.5},
    "professional": {"H": 304, "W": 94, "t": 5, "arm": 31, "bw": 36, "bh": 64, "pump": 38, "wheel": 6, "tube": 3.4},
}

COLOURS = {
    "rounded": {"fluid": "#8fd0ff", "bag": "#eaf6ff", "metal": "#b8c2cc", "pump": "#4fadc6", "screen": "#55626e",
                "trace": "#7be08a", "wheel": "#5a6470", "line": "#2c3a42"},
    "simple": {"fluid": "#7cbcf5", "bag": "#e8f3fc", "metal": "#a9b3bd", "pump": "#3f9dba", "screen": "#55626e",
               "trace": "#7be08a", "wheel": "#5f6a76", "line": "#3a4d57"},
    "professional": {"fluid": "#6f9fc4", "bag": "#e6eff4", "metal": "#b7bfc7", "pump": "#6d929d", "screen": "#4d5963",
                     "trace": "#86c994", "wheel": "#565e68", "line": "#35424a"},
}


def joints(P):
    return {"body": (0.0, 0.0), "pump": (0.0, -P["H"] * 0.48), "tube": (-P["arm"], -P["H"] * 0.62),
            "bag": (-float(P["arm"]), -P["H"] + 8.0)}


def _body(r, style, P):
    H, W, t, R, arm = P["H"], P["W"], P["t"], P["wheel"], P["arm"]
    for x in (-W / 2 + R, 0.0, W / 2 - R):
        r.circle(x, -R, R, "$wheel")
    y = -2 * R - 1
    poly(r, style, [[-W / 2 + 1, y + 3], [-W / 2 + 1, y - 4], [-t, y - 17], [t, y - 17], [W / 2 - 1, y - 4], [W / 2 - 1, y + 3],
                    [t, y - 3], [-t, y - 3]], "$metal", rad=3.0)
    if style == "rounded":
        r.capsule([0, y - 14], [0, -H + t], t / 2, fill="$metal")
    else:
        r.rect(-t / 2, -H + t / 2, t, H - t / 2 + y - 14, "$metal")
    r.rrect(-t * 0.95, -H * 0.36, t * 1.9, 13, 3 if style == "rounded" else 0, "$wheel")
    # hook bar: turned-up ends
    poly(r, style, [[-arm - 9, -H], [-arm - 9 + t, -H], [-arm - 9 + t, -H + 7], [arm + 9 - t, -H + 7], [arm + 9 - t, -H],
                    [arm + 9, -H], [arm + 9, -H + 7 + t], [-arm - 9, -H + 7 + t]], "$metal", rad=1.5)


def _pump(r, style, P):
    w, y = P["pump"], -P["H"] * 0.54
    h = w * 0.95
    slab(r, style, -w / 2, y, w, h, "$pump", shade=style != "rounded")
    r.rrect(-w / 2 + 6, y + 6, w - 12, h * 0.36, 3 if style == "rounded" else 0, "$screen")
    r.rect(-w / 2 + 11, y + 6 + h * 0.09, (w - 22) * 0.7, h * 0.2, "$trace", stroke="none")
    for i in (-1, 0, 1):
        r.circle(i * w * 0.26, y + h * 0.72, 4.2, "$bag", stroke="none")


def _tube(r, style, P):
    """From the drip chamber down in a loop to the pump's side."""
    H, a, bh, w = P["H"], P["arm"], P["bh"], P["pump"]
    y0 = -H + 14 + bh + 22
    y1 = -P["H"] * 0.54 + w * 0.6
    pts = [[-a, y0 - 4], [-a - 1, y0 + 20], [-a - 5, y1 - 20], [-a - 3, y1 + 6], [-w / 2 - 5, y1 + 10], [-w / 2 + 1, y1]]
    r.line(pts, "$line", P["tube"], smooth=True)


def _bag(r, style, P):
    """A clear bag, two thirds full, its label, the drip chamber under it."""
    H, a, w, h = P["H"], P["arm"], P["bw"], P["bh"]
    x, y = -a - w / 2, -H + 14
    if style == "simple":
        out = [[x + 7, y], [x + w - 7, y], [x + w, y + 8], [x + w, y + h - 11], [-a + 7, y + h], [-a - 7, y + h], [x, y + h - 11],
               [x, y + 8]]
        r.poly(out, "$bag")
    else:
        r.rrect(x, y, w, h, 11 if style == "rounded" else 6, "$bag")
    r.rrect(-a - 7, y + h - 1, 14, 20, 3 if style != "simple" else 0, "$bag")
    m = 5 if style == "rounded" else 4
    ly = y + h * 0.36
    if style == "simple":
        r.poly([[x + m, ly], [x + w - m, ly], [x + w - m, y + h - 13], [-a + 6, y + h - m], [-a - 6, y + h - m],
                [x + m, y + h - 13]], "$fluid", stroke="none")
    else:
        r.rrect(x + m, ly, w - 2 * m, y + h - m - ly, 6 if style == "rounded" else 3, "$fluid", stroke="none")
    r.rect(-a - w * 0.25, y + h * 0.5, w * 0.5, h * 0.24, "$bag", stroke="none")
    r.rect(-a - 4, y + h + 7, 8, 9, "$fluid", stroke="none")


DRAW = (("body", _body), ("pump", _pump), ("tube", _tube), ("bag", _bag))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Drip stand", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} drip stand seen front-on: a steel pole on a wheeled base, a clear fluid bag hanging from its hook with a drip chamber and a tube down to a blue infusion pump. Room fixture: stands in a floor slot beside a bed."
    return r


if __name__ == "__main__":
    sys.exit(run("drip_stand", build))
