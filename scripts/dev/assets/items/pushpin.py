#!/usr/bin/env python3
"""Pushpin in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the plastic head) + needle (the steel pin, its own part: another material sticking
  out of the silhouette), the same in every style;
- ``PROPS``: proportions per style (cap, waist, collar, needle);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the blue / green / yellow colour variants.

    python scripts/dev/assets/items/pushpin.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/pushpin.py --style simple --save

Side view of an office pushpin standing upright on its point (stuck in the board): a flat round cap, a grip
waist, a wider collar disc, a short silver needle. Rounded = chunky soft blobs (pill cap, egg waist, soft
collar), flat with the right side shaded; simple = straight-sided cut-card blocks, one straight-chord shade;
professional = real-ratio pin with a concave grip, thin colour edges, hard shade + white gloss streaks.

Rig coords: y down, ground at y 0, x 0 under the pin; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="pushpin", name="pushpin", emoji="1F4CC", group="objects", subgroup="office",
            tags=["pushpin", "pin", "thumbtack", "drawing pin", "notice board", "office", "map pin"],
            kind="object", template="object_rigid", drawn="side", main="plastic", tier=1,
            aliases=["thumbtack", "drawing pin", "push pin"])

SKELETON = {"body": (None, 0), "needle": ("body", -1)}

PROPS = {
    "rounded": {"needle": (52, 13), "collar": (70, 20), "waist": (40, 44, 36, 42), "cap": (94, 30),
                "size": {"h": 2.4, "w": 1.5}},
    "simple": {"needle": (58, 10), "collar": (64, 15), "waist": (46, 36, 30, 34), "cap": (86, 24),
               "size": {"h": 2.4, "w": 1.4}},
    "professional": {"needle": (66, 8), "collar": (60, 12), "waist": (50, 32, 24, 30), "cap": (78, 18),
                     "size": {"h": 2.4, "w": 1.3}},
}


def levels(P):
    """y of the collar bottom, collar top (= waist bottom), waist top (= cap bottom), cap top."""
    yc = -P["needle"][0]
    yw = yc - P["collar"][1]
    yk = yw - P["waist"][0]
    yt = yk - P["cap"][1]
    return yc, yw, yk, yt


def joints(P):
    yc, yw, yk, yt = levels(P)
    return {"body": (0, (yc + yt) / 2), "needle": (0, yc)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def ell_pts(cx, cy, rx, ry, a0, a1, n=12):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def draw_rounded(r, J, P):
    yc, yw, yk, yt = levels(P)
    nl, nw = P["needle"]
    cw, ch = P["collar"]
    wh, wt, wm, wb = P["waist"]
    kw, kh = P["cap"]
    part(r, J, "body")
    r.ellipse(0, (yk + yw) / 2, wm / 2 + 3, wh / 2 + 10, "$plastic")
    r.poly(crescent(0, (yk + yw) / 2, wm / 2, wh / 2 + 7, -60, 75, 11), "$plastic.shade", smooth=True,
           stroke="none")
    r.rrect(-cw / 2, yw - 2, cw, ch + 2, ch / 2, "$plastic")
    r.rrect(-kw / 2, yt, kw, kh, kh / 2, "$plastic")
    r.poly(crescent(0, yw + ch / 2, cw / 2 - 4, ch / 2 - 3, -10, 110, 7), "$plastic.shade", smooth=True,
           stroke="none")
    r.poly(crescent(0, yt + kh / 2, kw / 2 - 4, kh / 2 - 4, -20, 110, 10), "$plastic.shade", smooth=True,
           stroke="none")
    part(r, J, "needle")
    r.poly([(-nw / 2, yc - 8), (nw / 2, yc - 8), (nw / 2 - 1, yc + nl * 0.55), (2.2, -2.5), (0, 0),
            (-2.2, -2.5), (-nw / 2 + 1, yc + nl * 0.55)], "$metal", smooth=True)
    r.poly([(0.5, yc + 2), (nw / 2 - 1.5, yc + 2), (nw / 2 - 2, yc + nl * 0.55), (0.5, -10)], "$metal.shade",
           stroke="none")


def draw_simple(r, J, P):
    yc, yw, yk, yt = levels(P)
    nl, nw = P["needle"]
    cw, ch = P["collar"]
    wh, wt, wm, wb = P["waist"]
    kw, kh = P["cap"]
    c = 3.0
    head = [(-kw / 2 + c, yt), (kw / 2 - c, yt), (kw / 2, yt + c), (kw / 2, yk - c), (kw / 2 - c, yk),
            (wt / 2, yk), (wm / 2, yk + wh * 0.55), (wb / 2, yw),
            (cw / 2 - c, yw), (cw / 2, yw + c), (cw / 2, yc - c), (cw / 2 - c, yc),
            (-cw / 2 + c, yc), (-cw / 2, yc - c), (-cw / 2, yw + c), (-cw / 2 + c, yw),
            (-wb / 2, yw), (-wm / 2, yk + wh * 0.55), (-wt / 2, yk),
            (-kw / 2 + c, yk), (-kw / 2, yk - c), (-kw / 2, yt + c)]
    part(r, J, "body")
    r.poly(head, "$plastic")
    _, dark = chord_split(head, (-kw * 0.1, yc + 4), (kw * 0.75, yt - 4), least=6)
    if dark:
        r.poly(dark, "$plastic.shade", stroke="none")
    cap = [(-kw / 2 + c, yt), (kw / 2 - c, yt), (kw / 2, yt + c), (kw / 2, yk - c), (kw / 2 - c, yk),
           (-kw / 2 + c, yk), (-kw / 2, yk - c), (-kw / 2, yt + c)]
    _, dark = chord_split(cap, (kw * 0.1, yk + 1), (kw * 0.5 + 1, yt + kh * 0.25), least=6)
    if dark:
        r.poly(dark, "$plastic.shade", stroke="none")
    part(r, J, "needle")
    needle = [(-nw / 2, yc - 6), (nw / 2, yc - 6), (nw / 2, yc + nl * 0.62), (0, 0), (-nw / 2, yc + nl * 0.62)]
    r.poly(needle, "$metal")
    r.poly([(0, yc), (nw / 2 - 0.8, yc), (nw / 2 - 0.8, yc + nl * 0.62), (0, -8)], "$metal.shade",
           stroke="none")


def draw_professional(r, J, P):
    yc, yw, yk, yt = levels(P)
    nl, nw = P["needle"]
    cw, ch = P["collar"]
    wh, wt, wm, wb = P["waist"]
    kw, kh = P["cap"]
    rad = 3.0
    part(r, J, "body")
    dome = ell_pts(0, yt + 4, kw / 2 - rad, 4, 180, 360, 10)
    right = [(kw / 2, yt + 4 + rad), (kw / 2, yk - rad), (kw / 2 - rad, yk)]
    grip_r = [(wm / 2 + (wt / 2 - wm / 2) * (1 - t / 3) ** 2 if t <= 3 else
               wm / 2 + (wb / 2 - wm / 2) * ((t - 3) / 3) ** 2, yk + wh * t / 6) for t in range(0, 7)]
    coll_r = [(cw / 2 - rad, yw), (cw / 2, yw + rad), (cw / 2, yc - rad), (cw / 2 - rad, yc)]
    right_side = right + grip_r + coll_r
    left_side = [(-x, y) for x, y in reversed(right_side)]
    head = dome + right_side + left_side
    r.poly(head, "$plastic")
    gshade = [(x - 0.8, y) for x, y in grip_r] + [(wb / 2 * 0.35, yw), (wm / 2 * 0.3, yk + wh / 2),
                                                   (wt / 2 * 0.35, yk)]
    r.poly(gshade, "$plastic.shade", stroke="none")
    r.poly([(cw * 0.12, yw + 1), (cw / 2 - 1, yw + 1.5), (cw / 2 - 1, yc - 1.5), (cw * 0.12, yc - 1)],
           "$plastic.shade", stroke="none")
    r.poly([(kw * 0.18, yk - 4.5), (kw / 2 - 1, yk - 4.5), (kw / 2 - 1, yk - 1.5), (kw / 2 - 2.5, yk - 0.8),
            (kw * 0.18, yk - 0.8)], "$plastic.shade", stroke="none")
    r.ellipse(-kw * 0.24, yt + 5.5, 12, 2.2, "#ffffff", stroke="none")
    r.ellipse(-wm / 2 + 3.6, yk + wh * 0.45, 2.0, wh * 0.28, "$plastic.light", stroke="none")
    part(r, J, "needle")
    r.poly([(-nw / 2, yc - 5), (nw / 2, yc - 5), (nw / 2, yc + nl * 0.7), (0.6, -1.2), (0, 0), (-0.6, -1.2),
            (-nw / 2, yc + nl * 0.7)], "$metal")
    r.poly([(0.6, yc), (nw / 2 - 0.7, yc), (nw / 2 - 0.7, yc + nl * 0.7), (0.4, -6)], "$metal.shade",
           stroke="none")
    r.poly([(-nw / 2 + 0.9, yc + 4), (-nw / 2 + 3.1, yc + 4), (-nw / 2 + 3.1, yc + nl * 0.6),
            (-nw / 2 + 0.9, yc + nl * 0.6)], "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"plastic": "#e8443a", "metal": "#b8c4d2", "line": "#5a1410"},
    "simple": {"plastic": "#e8443a", "metal": "#b8c4d2", "line": "#94261f"},
    "professional": {"plastic": "#c94a3f", "metal": "#c4cad1", "line": "#501d19"},
}
VARIANTS = {
    "blue": {"rounded": {"plastic": "#3d8bff", "line": "#143468"},
             "simple": {"plastic": "#3d8bff", "line": "#1f4f99"},
             "professional": {"plastic": "#3a7cc4", "line": "#17324f"}},
    "green": {"rounded": {"plastic": "#5cc46a", "line": "#1f4a24"},
              "simple": {"plastic": "#5cc46a", "line": "#2e7a38"},
              "professional": {"plastic": "#4e9a58", "line": "#1f3e23"}},
    "yellow": {"rounded": {"plastic": "#ffd23f", "line": "#5a3a10"},
               "simple": {"plastic": "#ffd23f", "line": "#8c6512"},
               "professional": {"plastic": "#e2b843", "line": "#5a4518"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft cap, egg grip and collar disc on a thick soft-pointed needle",
        "simple": "straight-sided cap slab, tapered grip and collar on a sharp needle, one chord shade",
        "professional": "real-ratio pin with a domed cap, concave grip, thin collar and slim needle, gloss streaks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Pushpin", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (f"{style.capitalize()} red office pushpin standing upright on its point, side view: "
                             f"{LOOK[style]}; colour variants blue, green and yellow.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "pushpin"),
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
        sheet.save(os.path.join(a.out, f"pushpin-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
