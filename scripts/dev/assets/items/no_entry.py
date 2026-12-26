#!/usr/bin/env python3
"""No entry sign in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, pivot at the disc's centre, the lowest point on y 0) + shade (a steady overlay with the
  light-dependent shade / gloss, so a spin keeps the light top left), the same in every style; the built-in
  ``pulse`` (its default motion: a warning throb) grows it about the drawing centre;
- ``PROPS``: proportions per style (disc radius, bar size, facets, rim);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/no_entry.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/no_entry.py --style simple --save

The sign: a red disc with a white horizontal bar across the middle, face-on (a flat sign shows its face).
Styles differ by shape language: rounded = one soft disc, a fat round-ended bar, a soft shade crescent lower
right, no gloss; simple = a 12-facet disc, a crisp bar with small corners, one straight-chord shade lower right;
professional = a real road sign: thin white rim, red face, crisp bar with a pale underside strip, hard shade
crescent + white gloss streak.
No face. Usable as a scene sign or an effect beside a character (attach to the head, point top or side); it casts
no ground shadow (items row). No post: the emoji is the disc alone. Real size: a 60 cm road sign disc.

Rig coords: y down, the lowest point on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="no_entry", name="no entry", emoji="26D4", group="symbols", subgroup="warning",
            tags=["no entry", "forbidden", "prohibited", "stop", "do not enter", "sign", "road sign", "symbol"],
            kind="prop", template="object_rigid", size_cm={"h": 60, "w": 60}, drawn="side", main="sign", tier=1)

SKELETON = {"body": (None, 0, False), "shade": ("body", 1, True)}

PROPS = {
    "rounded": {"R": 70, "bw": 0.66, "bh": 0.21, "br": 0.5},
    "simple": {"R": 70, "bw": 0.68, "bh": 0.19, "br": 0.14, "n": 12},
    "professional": {"R": 72, "bw": 0.7, "bh": 0.17, "br": 0.12, "rim": 0.07},
}


def joints(P):
    c = (0.0, -float(P["R"]))
    return {"body": c, "shade": c}


def part(r, J, pid):
    parent, z, steady = SKELETON[pid]
    if steady:
        return r.part(pid, list(J[pid]), parent=parent, z=z, steady=True)
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def ngon(cx, cy, rad, n, rot=0.0):
    return [(round(cx + rad * math.cos(math.radians(rot + 360.0 * i / n)), 2),
             round(cy + rad * math.sin(math.radians(rot + 360.0 * i / n)), 2)) for i in range(n)]


def bar(r, P, cx, cy, fill):
    R = P["R"]
    w, h = 2 * P["bw"] * R, 2 * P["bh"] * R
    r.rect(cx - w / 2, cy - h / 2, w, h, fill, r=P["br"] * h, stroke="none")


def draw_rounded(r, J, P):
    cx, cy = J["body"]
    R = P["R"]
    part(r, J, "body")
    r.ellipse(cx, cy, R, R, "$sign")
    bar(r, P, cx, cy, "$bar")
    part(r, J, "shade")
    r.poly(crescent(cx, cy, R - 5, R - 5, -20, 110, 12), "$sign.shade", smooth=True, stroke="none")


def draw_simple(r, J, P):
    cx, cy = J["body"]
    R = P["R"]
    face = ngon(cx, cy, R, P["n"], 15)
    part(r, J, "body")
    r.poly(face, "$sign")
    bar(r, P, cx, cy, "$bar")
    part(r, J, "shade")
    a, b = (cx - 0.1 * R, cy + 1.02 * R), (cx + 1.02 * R, cy - 0.1 * R)
    lit, dark = chord_split(face, a, b, least=6)
    if dark:
        r.poly(dark, "$sign.shade", stroke="none")


def draw_professional(r, J, P):
    cx, cy = J["body"]
    R = P["R"]
    ri = R * (1 - P["rim"])
    part(r, J, "body")
    r.ellipse(cx, cy, R, R, "$rim")
    r.ellipse(cx, cy, ri, ri, "$sign")
    bar(r, P, cx, cy, "$bar")
    w, h = 2 * P["bw"] * R, 2 * P["bh"] * R
    s = h * 0.24
    r.rect(cx - w / 2 + 3, cy + h / 2 - s - 1, w - 6, s, "$bar.shade", r=s * 0.4, stroke="none")
    part(r, J, "shade")
    r.poly(crescent(cx, cy, ri - 1.5, ri - 1.5, -25, 115, 9), "$sign.shade", smooth=True, stroke="none")
    r.ellipse(cx - ri * 0.55, cy - ri * 0.55, 3.6, 12, "#ffffff", rotate=45, stroke="none")


COLOURS = {
    "rounded": {"sign": "#e8443a", "bar": "#fffaf2", "line": "#5a1410"},
    "simple": {"sign": "#e8443a", "bar": "#ffffff", "line": "#8c2620"},
    "professional": {"sign": "#c94a3f", "rim": "#f4f2ee", "bar": "#f8f6f2", "line": "#521d18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft red disc with a fat round-ended white bar", "simple": "a 12-facet red disc with a "
        "crisp white bar and a straight-chord shade", "professional": "a road sign: thin white rim, red face, "
        "white bar, hard shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("No entry", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    r.data["description"] = (f"{style.capitalize()} no entry sign, face-on: {LOOK[style]}. One piece (pulse throbs "
                             "it; spin / float move it, the shade stays lower right). No face, no post. A scene sign "
                             "or an effect beside a character: attach it to the head, point top or side.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "no_entry"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"no_entry-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
