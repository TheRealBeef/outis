#!/usr/bin/env python3
"""Office swivel chair, front-on, in every style (room fixture kit: _fixture.py).

    python scripts/dev/assets/items/office_chair.py              # check sheets
    python scripts/dev/assets/items/office_chair.py --save       # write the packs whose self-check is clear

Real size 62 x 105 x 60 cm. Floor item: at a desk.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, handle, poly, run, slab  # noqa: E402

META = dict(id="office_chair", name="office chair", group="objects", subgroup="household",
            tags=["office chair", "swivel chair", "desk chair", "chair", "office", "castors", "seat", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 105, "w": 64, "d": 60}, drawn="front",
            main="cloth", tier=2, aliases=["swivel chair", "desk chair"])
ABOUT = ("office swivel chair seen front-on: a padded back and seat, two armrests, a gas column and a star base on "
         "castors. Room fixture: stands on the floor at a desk.")

PROPS = {
    "rounded": {"B": 70, "BH": 62, "S": 78, "ST": 20, "arm": 9, "col": 12, "R": 40, "wheel": 7.5},
    "simple": {"B": 66, "BH": 62, "S": 74, "ST": 16, "arm": 7, "col": 10, "R": 39, "wheel": 6.5},
    "professional": {"B": 62, "BH": 66, "S": 70, "ST": 13, "arm": 5, "col": 8, "R": 39, "wheel": 5.5},
}
COLOURS = {
    "rounded": {"cloth": "#3f8fd2", "frame": "#6b7785", "metal": "#b8c2cc", "line": "#2b333c"},
    "simple": {"cloth": "#3a84c6", "frame": "#6b7683", "metal": "#aeb7c0", "line": "#36404a"},
    "professional": {"cloth": "#3d5f80", "frame": "#626a74", "metal": "#b9c1c9", "line": "#262b31"},
}


def _body(r, style, P):
    B, BH, S, ST, arm, col, R, wh = (P[k] for k in ("B", "BH", "S", "ST", "arm", "col", "R", "wheel"))
    seat = -62.0
    hub = -22.0
    for x, y in ((-R, -wh), (R, -wh), (-R * 0.5, -wh + 0.0), (R * 0.5, -wh + 0.0)):  # star base, far to near
        t = 4.0 if style != "professional" else 2.8
        if style == "simple":
            r.poly([[0, hub - t], [x, y - wh - t], [x, y - wh + t], [0, hub + t]], "$frame")
        else:
            r.capsule([0, hub], [x, y - wh], t, t * 0.8, fill="$frame")
    for x in (-R, R, -R * 0.5, R * 0.5):
        r.circle(x, -wh, wh, "$frame.shade")
        if style == "professional":
            r.circle(x, -wh, wh * 0.4, "$metal", stroke="none")
    slab(r, style, -col / 2, seat + ST - 4, col, -seat - ST + hub + 6, "$metal", shade=False)
    slab(r, style, -col * 0.9, hub - 6, col * 1.8, 12, "$frame", shade=False)
    slab(r, style, -8, seat - 26, 16, 30, "$frame", shade=False)
    y0 = -140.0
    if style == "professional":
        poly(r, style, [[-B * 0.42, y0], [B * 0.42, y0], [B / 2, y0 + 8], [B * 0.46, y0 + BH], [-B * 0.46, y0 + BH],
                        [-B / 2, y0 + 8]], "$cloth")
        r.poly([[B * 0.32, y0 + 5], [B / 2 - 2, y0 + 9], [B * 0.46 - 2, y0 + BH - 2], [-B * 0.4, y0 + BH - 2],
                [-B * 0.38, y0 + BH - 7], [B * 0.36, y0 + BH - 7]], "$cloth.shade", stroke="none")
        r.line([[-B * 0.4, y0 + 22], [B * 0.4, y0 + 22]], "$cloth.shade", 1.6)
        r.line([[-B * 0.4, y0 + 42], [B * 0.4, y0 + 42]], "$cloth.shade", 1.6)
    else:
        slab(r, style, -B / 2, y0, B, BH, "$cloth")
    for s in (-1, 1):
        x = s * (S / 2 + arm * 0.2)
        r.rect(x - arm / 2, seat - 25, arm, 30, "$frame", r=2 if style == "rounded" else 0)
        slab(r, style, x - arm * 1.1, seat - 31, arm * 2.2, arm + 1, "$frame", shade=False)
    slab(r, style, -S / 2, seat, S, ST, "$cloth", shade=style != "rounded")
    if style == "rounded":
        r.rrect(-S / 2 + 5, seat + ST * 0.62, S - 10, ST * 0.24, 2.0, "$cloth.shade", stroke="none")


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
