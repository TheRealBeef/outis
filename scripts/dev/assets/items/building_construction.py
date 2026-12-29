#!/usr/bin/env python3
"""Building construction in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the unfinished concrete frame) + mast (the tower crane's mast on its base) + jib
  (pivot on the mast top: boom, cab, counterweight) + prop (hook and steel beam, joint at the trolley) + cable (child
  of the load, pivot at the hook: it stretches up to the trolley), the same in every style;
- ``PROPS``: proportions per style (columns, storey height, slab, mast, boom, load);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the load states lowered / raised.

    python scripts/dev/assets/items/building_construction.py                   # every style: check sheets (no save)
    python scripts/dev/assets/items/building_construction.py --style simple --save

Styles differ by shape language: rounded = fat toy frame with soft corners, a solid crane with round pads; simple =
crisp cut-card frame, one straight chord shade, triangles cut on the crane; professional = slim real-ratio frame with
more bays, brick courses, reinforcing bars and a lattice crane with tie bars.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, even, fillet, in_px, shade_split, thick  # noqa: E402

META = dict(id="building_construction", name="building construction", emoji="1F3D7 FE0F", group="travel_places",
            subgroup="place-building", tier=2, kind="place", template="object_rigid", drawn="side", main="concrete",
            tags=["construction", "building", "building site", "crane", "tower crane", "scaffold", "concrete", "city"],
            aliases=["construction site", "building site", "tower crane"])
REAL_H = 2000

SKELETON = {"body": (None, 0), "mast": ("body", -2), "jib": ("mast", 1), "prop": ("jib", 4), "cable": ("prop", -1)}

# cols = column centres, cw = column half width, sh = storey height, slab = slab depth, up = columns of the extra
# storey (first, last index), stub = bare column height over it; mast = (x, half width); boom = (tip x, tail x,
# underside y, top y), apex y; load = (trolley x, hook y, beam half length, beam top y, beam bottom y);
# lift / drop = the load's travel up / down
PROPS = {
    "rounded": {"cols": (-88, -50, -12, 26), "cw": 6, "sh": 36, "slab": 9, "up": (0, 1), "stub": 14,
                "mast": (66, 9), "boom": (-88, 116, -160, -174), "apex": -194,
                "load": (3, -130, 26, -117, -106), "lift": 10, "drop": 34},
    "simple": {"cols": (-88, -50, -12, 26), "cw": 5.5, "sh": 36, "slab": 8, "up": (0, 1), "stub": 15,
               "mast": (62, 9), "boom": (-92, 112, -162, -175), "apex": -198,
               "load": (0, -132, 28, -117, -106), "lift": 12, "drop": 34},
    "professional": {"cols": (-92, -62, -32, -2, 28), "cw": 3.6, "sh": 32, "slab": 5.5, "up": (0, 2), "stub": 11,
                     "mast": (58, 7.5), "boom": (-98, 104, -160, -171), "apex": -194,
                     "load": (2, -130, 22, -118, -109), "lift": 14, "drop": 45},
}


def joints(P):
    lx, hy = P["load"][:2]
    mx, by = P["mast"][0], P["boom"][2]
    return {"body": (0, 0), "mast": (mx, 0), "jib": (mx, by), "prop": (lx, by), "cable": (lx, hy)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "prop") else None, z=z)


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def frame(P):
    """The frame's numbers: left, right, roof y of the two full storeys, top y and right edge of the extra one."""
    c, cw = P["cols"], P["cw"]
    a, b = P["up"]
    return c[0] - cw, c[-1] + cw, -2 * P["sh"], -3 * P["sh"], c[a] - cw, c[b] + cw


def bay(P, i, floor):
    """The opening between columns i and i + 1 on a floor (0 = ground), as (x0, y0, x1, y1)."""
    c, cw = P["cols"], P["cw"]
    return c[i] + cw, -(floor + 1) * P["sh"] + P["slab"], c[i + 1] - cw, -floor * P["sh"]


def toothed(x0, x1, y0, y1, n=3):
    """A brick wall still going up: full height on the left, stepping down to the right."""
    w, h = (x1 - x0) / n, (y1 - y0) / (n + 0.4)
    pts = [[x0, y1], [x0, y0]]
    for k in range(n):
        pts += [[x0 + (k + 1) * w, y0 + k * h], [x0 + (k + 1) * w, y0 + (k + 1) * h]]
    pts[-1][1] = y1
    return pts


def draw_rounded(r, J, P):
    c, cw = P["cols"], P["cw"]
    L, R, roof, top, uL, uR = frame(P)

    def soft(pts, rad, fill, **kw):
        r.poly(even(fillet(pts, rad, n=6), 2.5), fill, smooth=True, **kw)

    part(r, J, "body")
    soft(rect(L, roof, R, 0), 7, "$concrete")
    x0, y0, x1, y1 = bay(P, 0, 2)
    r.rrect(uL, top, uR - uL, roof - top + 14, 6, "$concrete", holes=[even(fillet(rect(x0, y0, x1, y1), 5), 2.5)])
    for i in range(P["up"][0], P["up"][1] + 1):
        r.rrect(c[i] - cw, top - P["stub"], 2 * cw, P["stub"] + 10, 4.5, "$concrete")
    for f in (0, 1):
        for i in range(len(c) - 1):
            x0, y0, x1, y1 = bay(P, i, f)
            y1 -= 3 if f == 0 else 0
            r.rrect(x0, y0, x1 - x0, y1 - y0, 4, "$inside", stroke="none")
            if f == 1 and i == 0:
                r.rrect(x0, y0 + 11, x1 - x0, y1 - y0 - 11, 4, "$brick", stroke="none")
            elif f == 0 and i != 1:
                r.rrect(x0, y0, x1 - x0, y1 - y0, 4, "$brick", stroke="none")
                r.rrect((x0 + x1) / 2 - 7, y0 + 5, 14, 13, 4, "$glass", stroke="none")
    mx, mw = P["mast"]
    tip, tail, by, ty = P["boom"]
    part(r, J, "mast")
    r.rrect(mx - mw, by - 4, 2 * mw, -by, 4, "$crane")
    r.rrect(mx - mw - 5, -12, 2 * mw + 10, 12, 5, "$concrete")
    for k in range(6):
        r.capsule([mx - 3.4, -30 - k * 21], [mx + 3.4, -38 - k * 21], 2.8, 2.8, "$crane.shade", stroke="none")
    part(r, J, "jib")
    soft([[tip, by], [tip, by - 9], [mx - 12, ty], [mx - 5, P["apex"]], [mx + 5, P["apex"]], [mx + 14, ty],
          [tail, by - 11], [tail, by]], [4, 4, 8, 5, 5, 8, 4, 4], "$crane")
    for k in range(7):
        r.circle(tip + 14 + k * 18, by - 5.6, 2.8, "$crane.shade", stroke="none")
    r.rrect(tail - 20, by - 10, 20, 27, 6, "$concrete")
    r.rrect(mx - mw - 17, by - 4, 24, 26, 7, "$crane")
    r.rrect(mx - mw - 13, by + 2, 13, 12, 4, "$glass", stroke="none")
    lx, hy, bl, b0, b1 = P["load"]
    part(r, J, "prop")
    r.rrect(lx - bl, b0, 2 * bl, b1 - b0, 5, "$steel")
    r.rrect(lx - 5.5, hy - 2, 11, 16, 5, "$hook")
    part(r, J, "cable")
    r.rect(lx - 2.8, by - 2, 5.6, hy - by + 2, "$hook", stroke="none")


def draw_simple(r, J, P):
    c, cw = P["cols"], P["cw"]
    L, R, roof, top, uL, uR = frame(P)
    a, b = [R + 2, -58], [-22, 0]

    def cut(pts, fill, a=a, b=b):
        lit, dark = shade_split(pts, a, b, least=5)
        if lit:
            r.poly(lit, fill, stroke="none")
        if dark:
            r.poly(dark, f"{fill}.shade", stroke="none")

    part(r, J, "body")
    r.rrect(L, roof, R - L, -roof, 1.5, "$concrete")
    x0, y0, x1, y1 = bay(P, 0, 2)
    r.rect(uL, top, uR - uL, roof - top + 6, "$concrete", holes=[rect(x0, y0, x1, y1)])
    for i in range(P["up"][0], P["up"][1] + 1):
        r.rect(c[i] - cw, top - P["stub"], 2 * cw, P["stub"] + 4, "$concrete")
    cut(rect(L, roof, R, 0), "$concrete")
    for f in (0, 1):
        for i in range(len(c) - 1):
            x0, y0, x1, y1 = bay(P, i, f)
            r.poly(rect(x0, y0, x1, y1), "$inside", stroke="none")
            if f == 1 and i == 0:
                r.poly(toothed(x0, x1, y0, y1), "$brick", stroke="none")
            elif f == 0 and i != 1:
                cut(rect(x0, y0, x1, y1), "$brick")
                r.poly(rect((x0 + x1) / 2 - 6.5, y0 + 6, (x0 + x1) / 2 + 6.5, y0 + 19), "$glass", stroke="none")
    mx, mw = P["mast"]
    tip, tail, by, ty = P["boom"]
    part(r, J, "mast")
    r.poly(rect(mx - mw, by - 2, mx + mw, -4), "$crane")
    r.poly([[mx - mw - 8, 0], [mx - mw - 4, -12], [mx + mw + 4, -12], [mx + mw + 8, 0]], "$concrete")
    y, n, x = -14, 8, mw - 1
    step = (-by - 14) / n
    for k in range(n):
        s = 1 if k % 2 else -1
        r.poly([[mx + s * x, y], [mx + s * x, y - step + 5], [mx - s * (x - 5), y - step / 2 + 2.5]], "$crane.shade",
               stroke="none")
        y -= step
    part(r, J, "jib")
    r.poly([[tip, by], [tip, by - 8], [mx - 8, ty], [mx - 4, P["apex"]], [mx + 4, P["apex"]], [mx + 8, ty],
            [tail, by - 10], [tail, by]], "$crane")
    n = 9
    step = (mx - 26 - tip) / n
    for k in range(n):
        x = tip + 4 + k * step
        h = 5.2 + 3.4 * k / n
        r.poly([[x, by - 1], [x + step - 3, by - 1], [x + step / 2 - 1.5, by - 1 - h]], "$crane.shade", stroke="none")
    r.poly(rect(tail - 18, by - 10, tail, by + 15), "$concrete")
    r.poly([[tail, by - 2], [tail, by + 15], [tail - 14, by + 15]], "$concrete.shade", stroke="none")
    r.poly([[mx - mw - 15, by - 2], [mx + 2, by - 2], [mx + 2, by + 22], [mx - mw - 9, by + 22],
            [mx - mw - 15, by + 13]], "$crane")
    r.poly([[mx - mw - 11.5, by + 3], [mx - mw - 1, by + 3], [mx - mw - 1, by + 13], [mx - mw - 11.5, by + 13]],
           "$glass", stroke="none")
    lx, hy, bl, b0, b1 = P["load"]
    part(r, J, "prop")
    r.poly(rect(lx - bl, b0, lx + bl, b1), "$steel")
    r.poly([[lx + bl, b0 + 1], [lx + bl, b1], [lx - 4, b1]], "$steel.shade", stroke="none")
    r.poly([[lx - 5, hy - 2], [lx + 5, hy - 2], [lx + 5, b0 + 2], [lx - 5, b0 + 2]], "$hook")
    part(r, J, "cable")
    r.rect(lx - 2.6, by - 1, 5.2, hy - by + 1, "$hook", stroke="none")


def zigzag(a, b, half, n, along_y=False):
    """The bracing of a lattice girder from a to b: a polyline bouncing between -half and +half in n panels."""
    pts = [[a + (b - a) * k / n, half if k % 2 else -half] for k in range(n + 1)]
    return [[v, u] for u, v in pts] if along_y else pts


def draw_professional(r, J, P):
    c, cw = P["cols"], P["cw"]
    L, R, roof, top, uL, uR = frame(P)
    part(r, J, "body")
    a, b = P["up"]
    holes = [rect(*bay(P, i, 2)) for i in range(a, b)]
    r.poly(rect(L, roof, R, 0), "$concrete")
    r.poly(rect(uL, top, uR, roof + 3), "$concrete", holes=holes)
    for i in range(a, b + 1):
        r.rect(c[i] - 1.4, top - P["stub"] - 7, 2.8, 12, "$rebar")
        r.rect(c[i] - cw, top - P["stub"], 2 * cw, P["stub"] + 2, "$concrete")
    for f in (0, 1):
        for i in range(len(c) - 1):
            x0, y0, x1, y1 = bay(P, i, f)
            r.poly(rect(x0, y0, x1, y1), "$inside")
            r.poly(rect(x0, y0, x1, y0 + 4), "$inside.shade", stroke="none")
            full = f == 0 and i in (0, 1, 3)
            if full:
                r.poly(rect(x0, y0, x1, y1), "$brick")
                r.poly(rect(x0, y0, x1, y0 + 3), "$brick.shade", stroke="none")
                r.poly(rect(x0 + 5, y0 + 6, x1 - 5, y1 - 8), "$glass")
                r.poly([[x0 + 6.5, y1 - 11], [x1 - 11, y0 + 7.5], [x1 - 8, y0 + 7.5], [x0 + 6.5, y1 - 8.6]],
                       "#ffffff", stroke="none")
            elif f == 1 and i < 2:
                wall = toothed(x0, x1, y0 + (0 if i == 0 else 9), y1, 3) if i else rect(x0, y0, x1, y1)
                r.poly(wall, "$brick")
                if not i:
                    r.poly(rect(x0, y0, x1, y0 + 3), "$brick.shade", stroke="none")
                    r.poly(rect(x0 + 5, y0 + 6, x1 - 5, y1 - 8), "$inside")
            elif f == 1:
                r.rect(x0, y1 - 10, x1 - x0, 2.6, "$crane", stroke="none")
    for i in range(len(c)):
        r.rect(c[i] + cw - 2.9, roof + P["slab"], 2.5, -roof - P["slab"], "$concrete.shade", stroke="none")
    for y in (roof, -P["sh"]):
        r.rect(L + 1, y + P["slab"] - 2.5, R - L - 2, 2.5, "$concrete.shade", stroke="none")
    mx, mw = P["mast"]
    tip, tail, by, ty = P["boom"]
    part(r, J, "mast")
    r.poly(rect(mx - mw, by, mx + mw, -6), "$crane")
    r.rect(mx - mw + 2.6, by + 20, 2 * mw - 5.2, -by - 28, "$inside", stroke="none")
    r.poly(thick([[mx + x, y] for x, y in zigzag(by + 20, -8, mw - 2.8, 11, True)], 2.5, join="mitre"), "$crane",
           stroke="none")
    r.poly(rect(mx - mw - 7, -8, mx + mw + 7, 0), "$concrete")
    r.rect(mx - mw - 6.4, -3.4, 2 * mw + 12.8, 3, "$concrete.shade", stroke="none")
    part(r, J, "jib")
    apex = P["apex"]
    for x, y in ((tip + 52, ty + 1.5), (tail - 12, ty + 1.5)):
        r.poly(thick([[mx, apex + 2], [x, y]], 2.6, join="mitre"), "$crane")
    r.poly([[mx - mw, by], [mx - mw, ty], [mx - 2.6, apex], [mx + 2.6, apex], [mx + mw, ty], [mx + mw, by]], "$crane")
    x0, x1 = tip, mx - mw + 1
    r.poly([[x0, by], [x0, by - 7], [x0 + 12, ty], [x1, ty], [x1, by]], "$crane")
    mid, half = (by + ty) / 2, (by - ty) / 2 - 2.5
    r.rect(x0 + 13, ty + 2.5, x1 - x0 - 16, 2 * half, "$inside", stroke="none")
    r.poly(thick([[x, mid + y] for x, y in zigzag(x0 + 13, x1 - 3, half, 15)], 2.5, join="mitre"), "$crane",
           stroke="none")
    r.poly(rect(mx + mw - 1, by - 5, tail, by), "$crane")
    r.poly(rect(tail - 17, by - 8, tail, by + 13), "$concrete")
    r.rect(tail - 5, by - 7.4, 4.4, 19.8, "$concrete.shade", stroke="none")
    r.poly([[mx - mw - 13, by], [mx + 3, by], [mx + 3, by + 19], [mx - mw - 9, by + 19], [mx - mw - 13, by + 11]],
           "$crane")
    r.poly([[mx - mw - 11, by + 3], [mx - mw - 1, by + 3], [mx - mw - 1, by + 12], [mx - mw - 9.6, by + 12],
            [mx - mw - 11, by + 9]], "$glass")
    lx, hy, bl, b0, b1 = P["load"]
    part(r, J, "prop")
    for s in (-1, 1):
        r.poly(thick([[lx, hy + 1], [lx + s * (bl - 6), b0 + 1]], 2.4, join="mitre"), "$hook", stroke="none")
    r.poly(rect(lx - bl, b0, lx + bl, b1), "$steel")
    r.rect(lx - bl + 0.6, b0 + 5.6, 2 * bl - 1.2, b1 - b0 - 6.2, "$steel.shade", stroke="none")
    r.poly(rect(lx - 3.4, hy - 6, lx + 3.4, hy + 3), "$hook")
    part(r, J, "cable")
    r.rect(lx - 1.25, by - 1, 2.5, hy - by + 1, "$hook", stroke="none")


COLOURS = {
    "rounded": {"concrete": "#c3c9d1", "inside": "#5b6675", "brick": "#ff7a2e", "glass": "#bfe3ff",
                "crane": "#ffd23f", "steel": "#e8443a", "hook": "#6b7584", "line": "#30353d"},
    "simple": {"concrete": "#b9c0ca", "inside": "#5b6675", "brick": "#e8703a", "glass": "#bfe3ff",
               "crane": "#ffd23f", "steel": "#e8443a", "hook": "#6b7584", "line": "#474d57"},
    "professional": {"concrete": "#b4b8be", "inside": "#59616d", "brick": "#b5623c", "glass": "#a9cbe8",
                     "crane": "#e2b843", "steel": "#c94a3f", "hook": "#6b7380", "rebar": "#975f3c",
                     "line": "#3d4148"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat toy frame with soft corners and a solid crane",
        "simple": "a crisp cut-card frame with one straight shade cut and triangles on the crane",
        "professional": "a slim four-bay frame with reinforcing bars and a lattice crane with tie bars"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Building construction", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    length = P["load"][1] - P["boom"][2]
    for name, dy in (("lowered", P["drop"]), ("raised", -P["lift"])):
        r.state(name, {"prop": {"y": in_px(dy)}, "cable": {"scale_y": round((length + dy) / length, 3)}})
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    r.data["description"] = (f"{style.capitalize()} building construction, side ({LOOK[style]}): an unfinished grey "
                             "concrete frame with some brick walls in, a yellow tower crane beside it holding a red "
                             "steel beam on its hook; large scenery (no motion of its own); states lowered (the beam "
                             "set down on the roof slab) / raised (up under the boom).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "building_construction"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"building_construction-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
