#!/usr/bin/env python3
""""conductor's baton" in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the thin white stick) + handle (the cork bulb) + tip (drawing-less: the stick's point) +
  grip (drawing-less: the palm, on the cork);
- ``PROPS``: per style the stick's length and taper and the bulb's profile.

Bulb at the lower left, point up and to the right: the way it is held.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, spline  # noqa: E402

from _tool_kit import Frame, LINE_W, cli, dark, face, hull, spindle  # noqa: E402

META = dict(id="baton", name="conductor's baton", group="objects", subgroup="music",
            tags=["baton", "conductor", "conducting", "conduct", "orchestra", "choir", "music", "stick"],
            kind="object", template="object_rigid", drawn="side", main="stick", tier=2,
            aliases=["baton", "conducting baton", "conductor baton", "conductors baton"])

SKELETON = {"body": (None, 0, "body"), "handle": ("body", 1, None), "tip": ("body", 2, None),
            "grip": ("handle", 2, None)}
ANGLE = 35.0
REAL_LEN = 38.0

PROPS = {
    "rounded": {"L": 206, "w": (4.8, 3.4), "bulb": [(0, 5), (8, 13), (24, 15), (44, 9), (56, 7)], "grip": 24},
    "simple": {"L": 206, "w": (4.2, 2.7), "bulb": [(0, 8), (12, 14), (28, 13), (54, 6)], "grip": 24},
    "professional": {"L": 224, "w": (2.8, 1.5), "bulb": [(0, 3.5), (6, 8.5), (17, 10), (32, 6.5), (46, 3.8)],
                     "grip": 18},
}
COLOURS = {
    "rounded": {"stick": "#f7f5f2", "cork": "#e0934a", "line": "#3f3630"},
    "simple": {"stick": "#f7f5f2", "cork": "#d9914f", "line": "#5f5148"},
    "professional": {"stick": "#efedea", "cork": "#b98251", "line": "#46403b"},
}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


def draw(r, style, P, F, J):
    L, (w0, w1), prof = P["L"], P["w"], P["bulb"]
    s0, e = prof[-1][0] - 10, prof[-1][0]
    part(r, J, "body")
    if style == "rounded":
        r.capsule(F.pt(s0), F.pt(L - w1), w0, w1, fill="$stick")
    else:
        hull(r, style, F(spindle([(s0, w0), (L, w1)])), "$stick", 2)
        face(r, style, F([(e + 1, w0 * 0.15), (L - 2, w1 * 0.15), (L - 2, w1 - 0.6), (e + 1, w0 - 0.7)]),
             "$stick.shade", 0)
    part(r, J, "handle")
    if style == "simple":
        out = spindle(prof)
        hull(r, style, F(out), "$cork", 2)
        dark(r, F(spindle([(u, w - 1.2) for u, w in prof])), F.pt(-2, 0), F.pt(e, 1), "$cork.shade")
    else:
        top = spline([(u, -w) for u, w in prof], per=6, closed=False)
        out = top + [(u, -v) for u, v in reversed(top)]
        hull(r, style, F(out), "$cork", 3)
        k = 0.8 if style == "rounded" else 0.92
        low = clip([(u, v * k) for u, v in out], [(3, prof[2][1] * 0.2), (e - 4, 0.8), (e - 4, 40), (3, 40)])
        r.poly(F(low), "$cork.shade", stroke="none", smooth=style == "rounded")
        if style == "professional":
            face(r, style, F([(8, -6.2), (24, -5.6), (24, -3.4), (8, -3.6)]), "$cork.light", 1.5)
    part(r, J, "tip")
    part(r, J, "grip")


LOOK = {"rounded": "a fat toy stick on a round bulb", "simple": "a straight tapered stick on a faceted bulb",
        "professional": "a slim real-ratio stick on a pear-shaped cork"}


def build(style: str) -> Rig:
    P, F = PROPS[style], Frame(ANGLE)
    r = Rig("Conductor's baton", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    J = {"body": F.pt(P["L"] / 2), "handle": F.pt(P["bulb"][-1][0]), "tip": F.pt(P["L"]), "grip": F.pt(P["grip"])}
    draw(r, style, P, F, J)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_LEN / P["L"]
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 2.5}, **META)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} conductor's baton, cork bulb at the lower left, white point up to "
                             f"the right: {LOOK[style]}. Parts: body = the stick, tip = its point (the working end), "
                             "handle = the bulb, grip = the palm on it. " + r.wear_text())
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
