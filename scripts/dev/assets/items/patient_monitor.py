#!/usr/bin/env python3
"""Patient monitor (vital signs) in every style (room fixture, kit: _fixture.py): a screen on a wall rail with a heart
trace, a pulse wave and a breathing wave, a red heart, side buttons, two sensor leads hanging in loops.

- ``SKELETON``: body (wall rail, casing, screen, leads) + trace (the lines and the heart).

Real size 62 x 60 x 18 cm; hangs on a wall over the head of a bed.

    python scripts/dev/assets/items/patient_monitor.py              # check sheets
    python scripts/dev/assets/items/patient_monitor.py --save       # write the packs whose self-check is clear
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="patient_monitor", name="patient monitor", group="objects", subgroup="medical",
            tags=["patient monitor", "heart monitor", "ecg", "vital signs", "hospital", "medical", "screen", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 60, "w": 62, "d": 18}, drawn="front",
            main="casing", tier=2, aliases=["heart monitor", "vital signs monitor", "ecg monitor"])

SKELETON = {"body": (None, 0, "body"), "trace": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 140, "H": 100, "m": 11, "side": 20, "lead": 36, "ecg": 5.5},
    "simple": {"W": 140, "H": 98, "m": 10, "side": 19, "lead": 36, "ecg": 5},
    "professional": {"W": 144, "H": 98, "m": 8, "side": 18, "lead": 38, "ecg": 3.6},
}

COLOURS = {
    "rounded": {"casing": "#dfe7ee", "screen": "#4a5a6c", "ecg": "#6fe08a", "pulse": "#ffd23f", "breath": "#7cc8ff",
                "heart": "#ff5a5a", "metal": "#b8c2cc", "button": "#4fadc6", "line": "#2c3a42"},
    "simple": {"casing": "#d9e1e8", "screen": "#4c5b6a", "ecg": "#6fe08a", "pulse": "#ffd23f", "breath": "#7cbcf5",
               "heart": "#f25555", "metal": "#a9b3bd", "button": "#3f9dba", "line": "#3a4d57"},
    "professional": {"casing": "#d3dade", "screen": "#4a5763", "ecg": "#82cf93", "pulse": "#dcc05a", "breath": "#8fbfdf",
                     "heart": "#cf5550", "metal": "#b7bfc7", "button": "#6d929d", "line": "#35424a"},
}


def joints(P):
    y = -float(P["lead"])
    return {"body": (0.0, 0.0), "trace": (0.0, y - P["H"] / 2)}


def _screen(P):
    """(x, y, w, h) of the glass."""
    W, H, m = P["W"], P["H"], P["m"]
    return -W / 2 + m, -P["lead"] - H + m, W - 2 * m - P["side"], H - 2 * m


def _body(r, style, P):
    W, H, lead, side = P["W"], P["H"], P["lead"], P["side"]
    top = -lead - H
    t = {"rounded": 7, "simple": 6, "professional": 4.5}[style]
    for x0, x1, low, col in ((-W * 0.3, -W * 0.02, -t / 2, "$button"), (W * 0.08, W * 0.3, -11, "$heart")):
        mid = (x0 + x1) / 2
        r.line([[x0, -lead - 6], [x0 + 1, -lead * 0.5], [mid, low], [x1 - 1, -lead * 0.5], [x1, -lead - 6]], col, t, smooth=True)
    slab(r, style, -W * 0.22, top - 13, W * 0.44, 22, "$metal", shade=False)
    slab(r, style, -W / 2, top, W, H, "$casing", shade=style != "rounded", gloss=False)
    x, y, w, h = _screen(P)
    r.rrect(x, y, w, h, 7 if style == "rounded" else 2 if style == "simple" else 3, "$screen")
    bx = x + w + (W / 2 - x - w) / 2
    for i, col in enumerate(("$heart", "$button", "$button")):
        r.circle(bx, y + h * (0.18 + 0.3 * i), 5.2, col)


def _trace(r, style, P):
    x, y, w, h = _screen(P)
    t = P["ecg"]
    x0, x1 = x + 8, x + w - 26
    k = (x1 - x0)
    c = y + h * 0.33
    ecg = [(0, 0), (0.22, 0), (0.3, -5), (0.38, 4), (0.48, -16), (0.6, 14), (0.68, 0), (1, 0)]
    r.line([[x0 + k * u, c + v] for u, v in ecg], "$ecg", t, smooth=False)
    c2 = y + h * 0.65
    r.line([[x0 + k * u, c2 + v] for u, v in ((0, 3), (0.14, -6), (0.3, 3), (0.5, 3), (0.64, -6), (0.8, 3), (1, 3))], "$pulse",
           t * 0.85, smooth=style != "simple")
    c3 = y + h * 0.87
    r.line([[x0 + k * u, c3 + v] for u, v in ((0, 2), (0.25, -4), (0.5, 2), (0.75, -4), (1, 2))], "$breath", t * 0.85,
           smooth=style != "simple")
    hx, hy = x + w - 14, y + h * 0.27
    s = 7.5
    r.path(f"M {hx} {hy + s} L {hx - s} {hy - s * 0.1} C {hx - s * 1.3} {hy - s * 0.9} {hx - s * 0.3} {hy - s * 1.2} {hx} "
           f"{hy - s * 0.4} C {hx + s * 0.3} {hy - s * 1.2} {hx + s * 1.3} {hy - s * 0.9} {hx + s} {hy - s * 0.1} Z", "$heart",
           stroke="none")
    for q, col in ((0.6, "$pulse"), (0.82, "$breath")):
        r.rect(hx - 7, y + h * q - 1, 14, 6, col, stroke="none")


DRAW = (("body", _body), ("trace", _trace))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Patient monitor", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} patient monitor seen front-on: a light grey casing on a wall rail, a dark screen with a green heart trace, a yellow and a blue wave and a red heart, two sensor leads hanging below. Room fixture: hangs on a wall over a bed."
    return r


if __name__ == "__main__":
    sys.exit(run("patient_monitor", build))
